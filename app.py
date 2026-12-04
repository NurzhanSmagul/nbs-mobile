"""
NBS SOFT - StoryVideo AI  (версия 7.2 «Studio Pro»: новый дизайн, функции как в 6.3)
Создание:  идея -> сценарий (Claude) -> картинки (OpenAI) -> озвучка США (edge-tts)
Монтаж:    порядок сцен, текст, картинки и голос, движение, длительность,
           субтитры, плавные переходы, музыка -> MP4
Ключи: ANTHROPIC_API_KEY, OPENAI_API_KEY (переменные среды или прямо в окне).
Нужен FFmpeg (ffmpeg и ffprobe в PATH). Файлы emblem.png и logo.png лежат рядом.
"""
import asyncio
import base64
import hashlib
import json
import math
import platform
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import io
import datetime
import urllib.error
import webbrowser
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import ttk, messagebox, filedialog, simpledialog

try:
    import ffmpeg_fix as _FX
    _FX.ensure_path(Path.home() / "StoryVideoAI")
except Exception:
    pass
import anthropic
try:
    import claude_fix as _CF      # Claude Sonnet 5.5+: размышления не съедают ответ; выбор Sonnet/Opus
    _CF.install(anthropic)
except Exception:
    _CF = None
import edge_tts
from openai import OpenAI
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps, ImageTk

def _setup_ssl():
    """Сертификаты для всех сетевых библиотек (urllib, aiohttp/edge-tts): системное
    хранилище Windows плюс пакет certifi. В собранном .exe без этого бывает
    CERTIFICATE_VERIFY_FAILED и «голос Microsoft не ответил». Проверка сертификатов
    НЕ отключается."""
    import ssl
    try:
        import certifi
        cafile = certifi.where()
        os.environ.setdefault("SSL_CERT_FILE", cafile)
        os.environ.setdefault("REQUESTS_CA_BUNDLE", cafile)
    except Exception:
        cafile = None
    orig = ssl.create_default_context

    def patched(purpose=ssl.Purpose.SERVER_AUTH, *, cafile=None, capath=None, cadata=None):
        ctx = orig(purpose, cafile=cafile, capath=capath, cadata=cadata)
        if purpose == ssl.Purpose.SERVER_AUTH:
            try:
                ctx.load_default_certs()
            except Exception:
                pass
            if _CERTIFI:
                try:
                    ctx.load_verify_locations(cafile=_CERTIFI)
                except Exception:
                    pass
        return ctx
    globals()["_CERTIFI"] = cafile
    ssl.create_default_context = patched
    ssl._create_default_https_context = patched


_setup_ssl()
FROZEN = bool(getattr(sys, "frozen", False))
HERE = (Path(getattr(sys, "_MEIPASS", "") or Path(sys.executable).parent) if FROZEN
        else Path(__file__).resolve().parent)
if sys.platform == "darwin":      # программы из Finder не видят Homebrew в PATH
    os.environ["PATH"] = os.pathsep.join(["/opt/homebrew/bin", "/usr/local/bin",
                                          os.environ.get("PATH", "")])
for _d in (HERE / "ffmpeg_bin", Path(sys.executable).parent / "ffmpeg_bin"):
    try:
        if not _d.exists():
            continue
        _dirs = [_d]
        if sys.platform == "win32":      # ffmpeg.exe мог оказаться во вложенной папке (bin) после распаковки
            _dirs += [f.parent for f in _d.rglob("ffmpeg.exe")][:1]
        for _x in _dirs:
            os.environ["PATH"] = str(_x) + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass
CLAUDE_MODEL = "claude-sonnet-5-5"
IMAGE_MODEL = "gpt-image-1-mini"
IMAGE_QUALITY = "medium"          # low / medium / high  (цена и детализация)
# примерная цена картинки 1536x1024 в USD (страницы цен OpenAI), только для оценки
IMAGE_PRICES = {
    ("gpt-image-1-mini", "low"): 0.006, ("gpt-image-1-mini", "medium"): 0.015,
    ("gpt-image-1-mini", "high"): 0.052, ("gpt-image-1", "low"): 0.016,
    ("gpt-image-1", "medium"): 0.063, ("gpt-image-1", "high"): 0.25,
}
TTS_MODEL = "gpt-4o-mini-tts"
TTS_PRICE_PER_MIN = 0.015
CLAUDE_IN_PER_TOKEN, CLAUDE_OUT_PER_TOKEN = 2 / 1e6, 10 / 1e6
OPENAI_VOICES = {
    "Onyx: глубокий мужской (OpenAI, премиум)": "openai:onyx",
    "Echo: мужской (OpenAI, премиум)": "openai:echo",
    "Fable: рассказчик (OpenAI, премиум)": "openai:fable",
    "Ash: мужской, хрипловатый (OpenAI, премиум)": "openai:ash",
    "Ballad: мужской, мягкий (OpenAI, премиум)": "openai:ballad",
    "Verse: мужской, выразительный (OpenAI, премиум)": "openai:verse",
    "Alloy: нейтральный (OpenAI, премиум)": "openai:alloy",
    "Nova: женский (OpenAI, премиум)": "openai:nova",
    "Coral: женский, тёплый (OpenAI, премиум)": "openai:coral",
    "Shimmer: женский, светлый (OpenAI, премиум)": "openai:shimmer",
    "Sage: женский, спокойный (OpenAI, премиум)": "openai:sage",
}
# язык видео: подпись -> (название для Claude, код, голоса бесплатные edge-tts)
LANGS = {
    "Английский (США)": ("American English", "en", {
        "Гай: мужской, США": "en-US-GuyNeural",
        "Кристофер: мужской, низкий, США": "en-US-ChristopherNeural",
        "Эрик: мужской, США": "en-US-EricNeural",
        "Эндрю: мужской, тёплый, США": "en-US-AndrewNeural",
        "Брайан: мужской, рассказчик, США": "en-US-BrianNeural",
        "Роджер: мужской, зрелый, США": "en-US-RogerNeural",
        "Стеффан: мужской, спокойный, США": "en-US-SteffanNeural",
        "Райан: мужской, Британия": "en-GB-RyanNeural",
        "Томас: мужской, Британия": "en-GB-ThomasNeural",
        "Уильям: мужской, Австралия": "en-AU-WilliamNeural",
        "Дженни: женский, США": "en-US-JennyNeural",
        "Ария: женский, США": "en-US-AriaNeural",
        "Ава: женский, мягкий, США": "en-US-AvaNeural",
        "Эмма: женский, США": "en-US-EmmaNeural",
        "Мишель: женский, США": "en-US-MichelleNeural",
        "Соня: женский, Британия": "en-GB-SoniaNeural",
        "Либби: женский, Британия": "en-GB-LibbyNeural",
        "Наташа: женский, Австралия": "en-AU-NatashaNeural"}),
    "Испанский": ("Spanish", "es", {
        "Альваро: мужской, Испания": "es-ES-AlvaroNeural",
        "Эльвира: женский, Испания": "es-ES-ElviraNeural",
        "Хорхе: мужской, Мексика": "es-MX-JorgeNeural",
        "Далия: женский, Мексика": "es-MX-DaliaNeural",
        "Томас: мужской, Аргентина": "es-AR-TomasNeural",
        "Елена: женский, Аргентина": "es-AR-ElenaNeural",
        "Гонсало: мужской, Колумбия": "es-CO-GonzaloNeural",
        "Саломе: женский, Колумбия": "es-CO-SalomeNeural"}),
    "Немецкий": ("German", "de", {
        "Конрад: мужской": "de-DE-ConradNeural", "Киллиан: мужской": "de-DE-KillianNeural",
        "Катя: женский": "de-DE-KatjaNeural", "Амала: женский": "de-DE-AmalaNeural"}),
    "Французский": ("French", "fr", {
        "Анри: мужской": "fr-FR-HenriNeural", "Дениз: женский": "fr-FR-DeniseNeural",
        "Элоиза: женский": "fr-FR-EloiseNeural", "Жан: мужской, Канада": "fr-CA-JeanNeural"}),
    "Португальский (Бразилия)": ("Brazilian Portuguese", "pt", {
        "Антонио: мужской": "pt-BR-AntonioNeural", "Франсиска: женский": "pt-BR-FranciscaNeural",
        "Талита: женский": "pt-BR-ThalitaNeural"}),
    "Русский": ("Russian", "ru", {
        "Дмитрий: мужской": "ru-RU-DmitryNeural", "Светлана: женский": "ru-RU-SvetlanaNeural"}),
    "Казахский": ("Kazakh", "kk", {
        "Даулет: мужской": "kk-KZ-DauletNeural", "Айгуль: женский": "kk-KZ-AigulNeural"}),
    "Украинский": ("Ukrainian", "uk", {
        "Остап: мужской": "uk-UA-OstapNeural", "Полина: женский": "uk-UA-PolinaNeural"}),
    "Турецкий": ("Turkish", "tr", {
        "Ахмет: мужской": "tr-TR-AhmetNeural", "Эмель: женский": "tr-TR-EmelNeural"}),
    "Итальянский": ("Italian", "it", {
        "Диего: мужской": "it-IT-DiegoNeural", "Эльза: женский": "it-IT-ElsaNeural",
        "Изабелла: женский": "it-IT-IsabellaNeural"}),
    "Польский": ("Polish", "pl", {
        "Марек: мужской": "pl-PL-MarekNeural", "Зофья: женский": "pl-PL-ZofiaNeural"}),
    "Индонезийский": ("Indonesian", "id", {
        "Арди: мужской": "id-ID-ArdiNeural", "Гадис: женский": "id-ID-GadisNeural"}),
}
SAMPLE_TEXT = {
    "en": "The night was quiet, but Dale knew that something was wrong. He picked up the "
          "flashlight and slowly opened the door.",
    "es": "La noche estaba en silencio, pero Dale sabía que algo andaba mal. Tomó la linterna y "
          "abrió la puerta despacio.",
    "de": "Die Nacht war still, aber Dale wusste, dass etwas nicht stimmte. Er nahm die "
          "Taschenlampe und öffnete langsam die Tür.",
    "fr": "La nuit était calme, mais Dale savait que quelque chose n'allait pas. Il prit la "
          "lampe de poche et ouvrit lentement la porte.",
    "pt": "A noite estava quieta, mas Dale sabia que algo estava errado. Ele pegou a lanterna e "
          "abriu a porta devagar.",
    "ru": "Ночь была тихой, но Дэйл знал: что-то не так. Он взял фонарик и медленно открыл дверь.",
    "kk": "Түн тыныш болды, бірақ Дэйл бір нәрсенің дұрыс емес екенін сезді. Ол шамшырақты алып, "
          "есікті баяу ашты.",
    "uk": "Ніч була тихою, але Дейл знав: щось не так. Він узяв ліхтарик і повільно відчинив двері.",
    "tr": "Gece sessizdi ama Dale bir şeylerin ters gittiğini biliyordu. Fenerini alıp kapıyı "
          "yavaşça açtı.",
    "it": "La notte era silenziosa, ma Dale sapeva che qualcosa non andava. Prese la torcia e aprì "
          "lentamente la porta.",
    "pl": "Noc była cicha, ale Dale wiedział, że coś jest nie tak. Wziął latarkę i powoli otworzył "
          "drzwi.",
    "id": "Malam itu sunyi, tetapi Dale tahu ada yang tidak beres. Dia mengambil senter dan "
          "membuka pintu dengan perlahan.",
}
CHAPTERS_WORD = {"en": "Chapters", "es": "Capítulos", "de": "Kapitel", "fr": "Chapitres",
                 "pt": "Capítulos", "ru": "Главы", "kk": "Тараулар", "uk": "Розділи", "tr": "Bölümler",
                 "it": "Capitoli", "pl": "Rozdziały", "id": "Bab"}


LUMEAN = {"key": "", "voices": {}}          # ключ Lumean и ваши голоса: название -> ID шаблона
LUMEAN_API = "https://api.lumean.app/api/public"


def set_lumean(key, text):
    """Ключ Lumean и список голосов (по строке: «Название = ID шаблона»). Возвращает число пропущенных строк."""
    LUMEAN["key"] = (key or "").strip()
    vs, bad = {}, 0
    for line in (text or "").splitlines():
        line = line.strip().strip('"\'')
        if not line:
            continue
        m = re.match(r"^(.*?)\s*[=:|\t]\s*([^\s=|]{6,})$", line)
        if m:
            vs[(m.group(1).strip() or f"Голос {len(vs) + 1}")[:40]] = m.group(2).strip('"\'')
        elif re.match(r"^[^\s=|:]{6,}$", line):
            vs[f"Голос {len(vs) + 1}"] = line
        else:
            bad += 1
    LUMEAN["voices"] = vs
    return bad



# ---------------------------------------------------------------- Google Gemini: озвучка (AI Studio)
GEMINI = {"key": "", "model": "gemini-3.8-flash-tts"}
GEMINI_VOICES = {"Zephyr": "яркий", "Puck": "бодрый", "Charon": "информативный", "Kore": "твёрдый", "Fenrir": "эмоциональный",
                 "Leda": "молодой", "Orus": "твёрдый", "Aoede": "лёгкий", "Callirrhoe": "спокойный", "Autonoe": "яркий",
                 "Enceladus": "с придыханием", "Iapetus": "чёткий", "Umbriel": "спокойный", "Erinome": "чёткий", "Algenib": "хрипловатый",
                 "Achernar": "мягкий", "Gacrux": "взрослый", "Pulcherrima": "напористый", "Achird": "дружелюбный", "Zubenelgenubi": "непринуждённый",
                 "Vindemiatrix": "нежный", "Sadachbia": "живой", "Sadaltager": "знающий", "Sulafat": "тёплый", "Laomedeia": "бодрый",
                 "Schedar": "ровный", "Alnilam": "твёрдый", "Algieba": "плавный", "Despina": "плавный", "Rasalgethi": "информативный"}
GEMINI_API = "https://generativelanguage.googleapis.com/v1beta"


def _gemini_http(url, key, body, timeout=180):
    import urllib.request
    import urllib.error
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _gemini_err(raw):
    try:
        j = json.loads(raw.decode("utf-8", "replace"))
        return str((j.get("error") or {}).get("message") or j)[:300]
    except Exception:
        return raw[:200].decode("utf-8", "replace")


def _gemini_find_audio(o):
    """Ищет в ответе base64-звук (data). Возвращает bytes или None."""
    if isinstance(o, dict):
        d = o.get("data")
        if isinstance(d, str) and len(d) > 200:
            try:
                return base64.b64decode(d)
            except Exception:
                pass
        for v in o.values():
            r = _gemini_find_audio(v)
            if r:
                return r
    elif isinstance(o, list):
        for v in o:
            r = _gemini_find_audio(v)
            if r:
                return r
    return None


def gemini_say(text, voice, path, log=None):
    """Озвучка Google Gemini (ключ из Google AI Studio). Русский и казахский поддерживаются, язык определяется по тексту."""
    key = (GEMINI.get("key") or "").strip()
    if not key:
        raise RuntimeError("Не указан ключ Google AI Studio (окно «Ключи API»)")
    # Модель TTS иногда принимает текст за вопрос или команду («Представь…», «Не выходи…») и отвечает текстом (ошибка 400).
    # Лечим: префикс «Say:» (так модель понимает, что текст надо только озвучить) + запасные формулировки.
    prompts = ["Say: " + text, text, "Say: \u00ab" + text + "\u00bb"]

    def _mk(prompt):
        return [
            (GEMINI_API + "/models/gemini-2.5-flash-preview-tts:generateContent",
             {"contents": [{"parts": [{"text": prompt}]}],
              "generationConfig": {"responseModalities": ["AUDIO"],
                                   "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}),
            (GEMINI_API + "/interactions",
             {"model": GEMINI["model"], "input": [{"type": "user_input", "content": [{"type": "text", "text": prompt}]}],
              "response_format": {"type": "audio", "mime_type": "audio/l16", "sample_rate": 24000},
              "generation_config": {"speech_config": [{"voice": voice}]}}),
        ]
    attempts = [a_ for p_ in prompts for a_ in _mk(p_)]
    pcm, last = None, ""
    for url, body in attempts:
        for n in range(3):
            st, raw = _gemini_http(url, key, body)
            if st == 429 and n < 2:
                time.sleep(6 * (n + 1))
                continue
            break
        if st == 200:
            try:
                pcm = _gemini_find_audio(json.loads(raw.decode("utf-8")))
            except Exception:
                pcm = None
            if pcm:
                break
            last = "пустой ответ"
        elif st in (400, 401, 403) and "API key" in _gemini_err(raw):
            raise RuntimeError("Google не принял ключ: " + _gemini_err(raw))
        else:
            last = "%s: %s" % (st, _gemini_err(raw))
    if not pcm:
        raise RuntimeError("Gemini не озвучил текст (%s)" % last)
    import wave
    import tempfile
    tmp = Path(tempfile.gettempdir()) / ("gm_%s.wav" % uuid.uuid4().hex[:10])
    try:
        if pcm[:4] == b"RIFF":
            tmp.write_bytes(pcm)
        else:
            with wave.open(str(tmp), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(24000)
                w.writeframes(pcm)
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp, "-ar", "44100", "-ac", "1", "-b:a", "128k", path])
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    if Path(path).stat().st_size < 500:
        raise RuntimeError("Gemini вернул пустой звук")



# ---------------------------------------------------------------- ElevenLabs: озвучка по API
ELEVEN = {"key": "", "voices": {}, "model": "eleven_multilingual_v2"}
ELEVEN_API = "https://api.elevenlabs.io/v1"
ELEVEN_MODELS = ("eleven_multilingual_v2", "eleven_v3", "eleven_turbo_v2_5", "eleven_flash_v2_5")


def set_eleven(key, text, model=""):
    """Ключ ElevenLabs и голоса: по строке «Название = ID голоса». Возвращает число непонятых строк."""
    ELEVEN["key"] = (key or "").strip()
    m_ = (model or "").strip()
    ELEVEN["model"] = m_ or "eleven_multilingual_v2"
    vs, bad = {}, 0
    for line in (text or "").splitlines():
        line = line.strip().strip("«»\"'")
        if not line:
            continue
        m = re.match(r"^(.*?)\s*[=:|\t]\s*([A-Za-z0-9]{12,40})\s*[»\"']*$", line)
        if m:
            vs[(m.group(1).strip().strip("«»\"'") or f"Голос {len(vs) + 1}")[:40]] = m.group(2)
        elif re.match(r"^[A-Za-z0-9]{16,40}$", line):
            vs[f"Голос {len(vs) + 1}"] = line
        else:
            bad += 1
    ELEVEN["voices"] = vs
    return bad


def eleven_say(text, voice_id, path, log=None):
    """Озвучка ElevenLabs. Платно (тариф ElevenLabs). Возвращает mp3."""
    import urllib.request
    import urllib.error
    key = (ELEVEN.get("key") or "").strip()
    if not key:
        raise RuntimeError("Не указан ключ ElevenLabs (окно «Ключи API»)")
    body = {"text": text, "model_id": ELEVEN.get("model") or "eleven_multilingual_v2"}
    if body["model_id"] != "eleven_v3":
        body["voice_settings"] = {"stability": 0.5, "similarity_boost": 0.75, "style": 0.2, "use_speaker_boost": True}
    url = "%s/text-to-speech/%s?output_format=mp3_44100_128" % (ELEVEN_API, voice_id)
    last = ""
    for attempt in range(4):
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                data = r.read()
            if len(data) < 500:
                raise RuntimeError("ElevenLabs вернул пустой звук")
            Path(path).write_bytes(data)
            return
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                j = json.loads(raw.decode("utf-8", "replace"))
                det = j.get("detail")
                det = det.get("message") if isinstance(det, dict) else (det if isinstance(det, str) else json.dumps(det, ensure_ascii=False))
            except Exception:
                det = raw[:200].decode("utf-8", "replace")
            last = "%s: %s" % (e.code, str(det)[:240])
            if e.code in (429, 500, 502, 503) and attempt < 3:
                time.sleep(4 * (attempt + 1))
                continue
            if e.code == 401:
                raise RuntimeError("ElevenLabs не принял ключ (401): " + str(det)[:200])
            if e.code == 402 or "quota" in str(det).lower():
                raise RuntimeError("В ElevenLabs закончились символы или нужен платный тариф: " + str(det)[:200])
            if e.code in (400, 404, 422):
                raise RuntimeError("ElevenLabs отказал (%s). Проверьте ID голоса и модель. %s" % (e.code, str(det)[:240]))
            raise RuntimeError("ElevenLabs: " + last)
        except urllib.error.URLError as e:
            last = str(e.reason)[:120]
            time.sleep(3)
    raise RuntimeError("ElevenLabs не ответил (%s)" % last)


def voices_for(lang_label):
    name, code, edge = LANGS.get(lang_label, LANGS["Английский (США)"])
    v = dict(edge)
    v.update(OPENAI_VOICES)
    for lab, tpl in LUMEAN["voices"].items():
        v["Lumean: " + lab] = "lumean:" + tpl
    for lab, vid in ELEVEN["voices"].items():
        v["ElevenLabs: " + lab] = "eleven:" + vid
    for gn, gd in GEMINI_VOICES.items():
        v["Gemini: %s (%s)" % (gn, gd)] = "gemini:" + gn
    return v


def _lumean_http(method, url, key, body=None, timeout=60):
    import urllib.request
    import urllib.error
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("X-API-KEY", key)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers or {})


def lumean_speak(text, tpl, path, log=None):
    """Озвучка через Lumean: заказ по шаблону голоса, ожидание, скачивание. Платно (списывается с баланса Lumean)."""
    key = (LUMEAN.get("key") or "").strip()
    if not key:
        raise RuntimeError("Не указан ключ Lumean (окно «Ключи API»)")
    st = 0
    raw, hd = b"", {}
    for attempt in range(4):
        tid = int(tpl) if str(tpl).strip().isdigit() else str(tpl).strip()
        st, raw, hd = _lumean_http("POST", LUMEAN_API + "/orders", key, {"template_id": tid, "input_text": text})
        if st == 429 and attempt < 3:
            try:
                wait = min(30, int(hd.get("Retry-After", 5)))
            except (TypeError, ValueError):
                wait = 5
            time.sleep(wait)
            continue
        break
    if st == 401:
        raise RuntimeError("Lumean не принял ключ (401)")
    if st not in (200, 201):
        try:
            j_ = json.loads(raw.decode("utf-8", "replace"))
            det = "; ".join([str(j_.get("message") or "")] + [str(x) for v_ in (j_.get("errors") or {}).values() for x in (v_ if isinstance(v_, list) else [v_])])
        except Exception:
            det = raw[:200].decode("utf-8", "replace")
        raise RuntimeError("Lumean отказал (%s): %s" % (st, det[:300]))
    oid = json.loads(raw.decode("utf-8"))["data"]["id"]
    t0, files = time.time(), None
    while time.time() - t0 < 300:
        st, raw, _ = _lumean_http("GET", LUMEAN_API + "/orders/" + str(oid), key)
        if st != 200:
            raise RuntimeError("Lumean: не удалось узнать статус заказа (%s)" % st)
        d = json.loads(raw.decode("utf-8"))["data"]
        status = d.get("status")
        if status in ("completed", "result_delivered"):
            files = (d.get("result") or {}).get("files") or []
            break
        if status in ("failed", "compensated", "cancelled", "partially_completed"):
            raise RuntimeError("Lumean не смог озвучить текст (статус %s). Проверьте баланс и ID голоса." % status)
        time.sleep(1.5)
    if not files:
        raise RuntimeError("Lumean не вернул файл вовремя")
    st, raw, _ = _lumean_http("POST", LUMEAN_API + "/storage/url", key, {"path": files[0]})
    if st != 200:
        raise RuntimeError("Lumean: нет ссылки на скачивание (%s)" % st)
    url = json.loads(raw.decode("utf-8"))["data"]["url"]
    import urllib.request
    with urllib.request.urlopen(url, timeout=120) as r:
        Path(path).write_bytes(r.read())
    if Path(path).stat().st_size < 500:
        raise RuntimeError("Lumean вернул пустой звук")


VOICES = voices_for("Английский (США)")
# стиль картинок: подпись -> английское описание (None: решает Claude)
STYLES = {
    "Минимализм: городское выживание": "minimalist flat 2D vector illustration, simple shapes without "
            "outlines, muted desaturated palette of teal, dusty orange and warm beige, soft "
            "gradients, smoky orange-lit city skyline at dusk, simple round-headed character "
            "with tiny dot eyes, an orange knit beanie and a teal jacket, black silhouettes in "
            "dark scenes, clean top-down city maps and infographic cards, vertical 9:16 "
            "composition, no text",
    "Кунг-фу кино 1930-х": "cinematic martial-arts period drama, 1930s southern China, warm sepia and "
            "muted jade palette, soft hazy window light with dust, shallow depth of field, "
            "anamorphic 35mm film look, grain, wooden courtyards, lanterns, traditional "
            "long gowns, dignified calm hero in a simple dark changshan, strong silhouettes, "
            "dramatic low-angle fight poses, no text",
    "Кунг-фу: тушь и акварель": "Chinese ink-wash painting meets cinematic martial arts, sumi-e brush "
            "strokes, textured rice paper, muted red and black with pale gold accents, "
            "flowing motion lines, misty mountains and old town streets, elegant dynamic "
            "kung fu poses, no text",
    "Выживание: плоский вектор": "flat 2D vector illustration, clean shapes without outlines, muted "
            "desaturated palette of olive green, dusty brown and barn red, soft gradient sky, "
            "simple minimalist stick-figure character with a round head and a cap, dark "
            "moody vignette in night scenes, vertical 9:16 composition, clean game-like look",
    "Выживание: схемы и карта": "clean top-down infographic map on beige graph paper, flat icons, "
            "dashed boundary lines, muted green and tan fields, no text, tactical "
            "survival-guide look, vertical 9:16 composition",
    "Кино": "cinematic film still, dramatic lighting, shallow depth of field, rich color grading, "
            "35mm anamorphic look",
    "Реализм": "photorealistic, natural light, ultra detailed, documentary photography, 8k",
    "Комикс": "bold comic book illustration, thick ink outlines, halftone shading, vivid flat colors",
    "Аниме": "anime style illustration, clean line art, expressive eyes, soft cel shading, "
             "vibrant sky and lighting",
    "Древний рисунок": "ancient cave painting and primitive petroglyph style, ochre and charcoal "
                       "pigments on rough stone wall, hand-drawn simple figures, earthy palette",
    "Мультфильм 3D": "stylized 3D animated movie look, soft global illumination, appealing "
                     "characters, smooth textures",
    "Тёмная графика": "dark graphic novel noir style, deep shadows, high contrast, limited "
                      "muted palette with one accent color",
    "Акварель": "delicate watercolor illustration, soft bleeding washes, visible paper texture, "
                "loose brush strokes, gentle pastel palette",
    "Масляная живопись": "classical oil painting, rich impasto brush strokes, chiaroscuro lighting, "
                         "museum-quality canvas texture, deep warm colors",
    "Карандаш и уголь": "detailed pencil and charcoal sketch on textured paper, cross-hatching, "
                        "smudged shadows, monochrome graphite tones",
    "Пиксель-арт": "retro pixel art, 16-bit video game look, limited color palette, crisp pixels, "
                   "dithered shading",
    "Пластилин": "claymation stop-motion look, handmade plasticine characters, visible fingerprints, "
                 "tiny miniature sets, soft studio lighting",
    "Бумажная аппликация": "layered paper-cut collage art, torn paper edges, soft drop shadows "
                           "between layers, handcrafted craft look",
    "Плоская графика": "modern flat vector illustration, clean geometric shapes, bold solid colors, "
                       "minimal explainer-video style, no gradients",
    "Киберпанк": "cyberpunk neon cityscape, rain-soaked streets, magenta and cyan glow, "
                 "holographic signs, high contrast night scene",
    "Ретро 80-х": "synthwave retro 1980s aesthetic, VHS grain, sunset gradients, chrome lettering "
                  "feel, grid horizon, warm analog glow",
    "Укиё-э": "Japanese ukiyo-e woodblock print, flat color areas, bold outlines, wave and "
              "mountain motifs, washi paper texture",
    "Средневековье": "medieval illuminated manuscript miniature, gold leaf details, flat "
                     "perspective, rich ink and tempera colors, parchment background",
    "Гравюра": "vintage engraving and etching style, fine line hatching, old encyclopedia "
               "illustration, sepia ink on aged paper",
    "Low-poly 3D": "low-poly 3D render, faceted geometric surfaces, soft gradients, "
                   "minimalist stylized scene, clean lighting",
    "Детская книга": "warm children's storybook illustration, gouache textures, rounded friendly "
                     "shapes, cozy colors, whimsical details",
    "Нуар": "black and white film noir, hard window-blind shadows, fog, high contrast, "
            "1940s detective atmosphere, grain",
    "Фэнтези арт": "epic fantasy concept art, painterly digital style, dramatic god rays, "
                   "majestic landscapes, detailed armor and magic glow",
    "Сюрреализм": "surrealist dreamlike painting, impossible scenes, melting forms, "
                  "Dali-inspired symbolism, soft hazy light",
    "Ужасы": "dark horror illustration, desaturated sickly palette, heavy fog, grainy texture, "
             "unsettling shadows, eerie atmosphere",
    "Космос": "cosmic sci-fi digital art, vivid nebulae, glowing planets, deep space blues and "
              "purples, volumetric light",
    "Тушь и сумиэ": "East Asian ink wash sumi-e painting, minimal brush strokes, negative space, "
                    "misty mountains, monochrome with a red seal accent",
    "Витраж": "stained glass window art, thick dark leading lines, jewel-tone translucent "
              "colors, glowing backlight",
    "Пастель и мел": "soft chalk pastel drawing, dusty textured strokes, warm sunset tones, "
                     "hand-drawn blackboard feel",
    "Свой стиль": "",
    "Решит Claude": None,
}

_NEW_STYLES = {
    # ---- как в роликах
    "Ночное такси: интерфейс-хоррор": "dark mobile-UI horror aesthetic, near-black navy background, flat vector dashcam and phone-screen cards, "
            "taximeter and map widgets, yellow route line, glowing white eyes in darkness, red warning accents, "
            "minimal faceless silhouettes, vertical 9:16 composition, no text",
    "Муравьи: подземный мультфильм": "cute 2D cartoon sticker characters with thick dark outlines and white sticker edge, big glossy eyes, "
            "tiny brown ant mascots in a warm cross-section underground world, textured soil and pebbles, soft vignette, "
            "warm brown and orange palette, children's animation look, no text",
    "Камера наблюдения: low-poly бар": "low-poly 3D isometric cctv view of a dark bar at night, faceted geometric people with thin red outlines, "
            "one orange accent jacket, deep black shadows, warm orange pendant lamp glows, top-down security camera angle, "
            "paper evidence cards and red stamps, vertical 9:16 composition, no text",
    "Вектор-селфи на закате": "flat vector close-up selfie illustration, expressive faces with rosy cheeks, spiky hair and red hoodie, "
            "phone in hand, violet to orange dusk sky with dark blue city blocks and glowing windows, falling snow bokeh, "
            "clean shapes, soft gradients, vertical 9:16 composition, no text",
    # ---- другие 2D
    "2D: чёрный контур, яркий цвет": "bold 2D cartoon with thick black outlines, saturated flat colors, simple shapes, clean cel look, "
            "expressive characters, energetic poses, no text",
    "2D: наклейки (стикеры)": "die-cut sticker illustration, thick white border, soft drop shadow, glossy flat colors, cute rounded characters, "
            "plain bright background, no text",
    "2D: ретро-мультфильм 1930-х": "vintage 1930s rubber-hose cartoon, black and white with grain, bouncy limbs, round pie-cut eyes, "
            "film scratches, flickering projector look, no text",
    "2D: поп-арт": "pop art illustration, halftone dots, bold primary colors, thick outlines, comic speech-bubble energy, "
            "high contrast, magazine cover look, no text",
    "2D: плакат СССР / конструктивизм": "constructivist propaganda poster style, bold red black and cream palette, diagonal composition, "
            "heroic flat figures, geometric shapes, paper grain, no text",
    "2D: маркер на белой доске": "hand-drawn marker doodles on a whiteboard, simple black stick people, blue and red highlights, "
            "explainer video sketch look, no text",
    "2D: нуар с красным акцентом": "black and white noir illustration with a single red accent color, hard shadows, rain, "
            "stylized silhouettes, graphic novel look, no text",
    "2D: детская книга, гуашь": "warm gouache children's picture book, soft rounded shapes, cozy colors, whimsical details, "
            "paper texture, no text",
    "2D: неон на чёрном": "neon line art on black, glowing cyan magenta and yellow outlines, minimal shapes, light trails, "
            "cyberpunk night mood, no text",
    "2D: аниме-экшен": "dynamic anime action frame, speed lines, dramatic low angle, vivid cel shading, glowing energy, "
            "painted sky, no text",
    "2D: чиби / каваи": "chibi kawaii style, huge heads, tiny bodies, pastel colors, sparkling eyes, soft blush, "
            "sweet background decorations, no text",
    "2D: изометрия, плоский вектор": "flat isometric vector illustration, clean geometric buildings and tiny people, soft shadows, "
            "bright limited palette, infographic mood, no text",
    "2D: комикс-хоррор": "horror comic page style, heavy ink hatching, sickly green and purple colors, "
            "twisted shadows, dripping title-card mood, no text",
    "2D: пиксель-арт, ретро-игра": "retro 16-bit pixel art game scene, limited color palette, chunky pixels, parallax layers, "
            "arcade feel, no text",
    # ---- 3D
    "3D: пластилин (стоп-моушен)": "3D claymation stop-motion look, plasticine characters with fingerprints, miniature handmade sets, "
            "soft studio light, shallow depth of field, no text",
    "3D: мультфильм студийного уровня": "high-end 3D animated feature film look, appealing stylized characters, big expressive eyes, "
            "soft global illumination, subsurface skin, cinematic colors, no text",
    "3D: low-poly": "low-poly 3D render, faceted triangles, flat shaded surfaces, soft gradients, clean lighting, "
            "minimal stylized scene, no text",
    "3D: изометрический диорама": "isometric 3D diorama on a floating tile, tiny detailed buildings and people, tilt-shift blur, "
            "warm soft light, toy-like look, no text",
    "3D: глянцевые игрушки": "glossy plastic 3D toy figures, rounded shapes, bright candy colors, soft reflections, studio backdrop, "
            "collectible vinyl toy look, no text",
    "3D: воксели (кубики)": "voxel 3D art, built from small cubes, blocky characters and landscapes, bright game palette, "
            "soft ambient occlusion, no text",
    "3D: игровой кинематограф": "cinematic 3D game render, realistic lighting, volumetric fog, detailed materials, "
            "dramatic camera angle, depth of field, no text",
    "3D: мобильная игра (cartoon)": "mobile game 3D cartoon art, chunky characters, bright saturated colors, bold rim light, "
            "clean glossy materials, fun and energetic, no text",
    "3D: бумажный театр": "layered paper-craft 3D diorama, cut-out paper layers with depth and shadows, warm backlight, "
            "handmade theater box look, no text",
    "3D: стекло и неон": "futuristic 3D glass and neon render, translucent materials, glowing edges, dark reflective floor, "
            "sci-fi interface mood, no text",
    "3D: LEGO-подобный (блоки)": "toy brick 3D render, characters and sets built from plastic interlocking bricks, "
            "glossy studs, macro photography lighting, no text",
    "3D: зомби-апокалипсис": "stylized 3D zombie apocalypse scene, ruined street, green-skinned zombies with exaggerated features, "
            "smoky orange sky, moody lighting, dramatic but not gory, no text",
    "3D: степь и кочевники": "epic stylized 3D Kazakh steppe, golden grass, white yurts, horses and eagles, snowy mountains, "
            "warm sunset light, cinematic composition, no text",
    # ---- казахстанские темы
    "Казахский орнамент: кошма и степь": "Kazakh national ornament style, red blue and gold felt-carpet patterns, horn and wave motifs, "
            "flat graphic composition with steppe silhouettes, no text",
    "Кочевники: эпическая иллюстрация": "epic painterly illustration of nomad warriors on horseback crossing the steppe, golden light, "
            "dust, flowing banners, dramatic clouds, no text",
    "Зомби-апокалипсис: комикс": "zombie apocalypse comic illustration, bold ink lines, green and rust palette, survivors in ruined city, "
            "dramatic framing, no text",
}
_last = {k: STYLES.pop(k) for k in ("Свой стиль", "Решит Claude") if k in STYLES}
STYLES.update(_NEW_STYLES)
STYLES.update(_last)
SUB_COLORS = {"Жёлтый": "FFD400", "Золото": "D4AF37", "Зелёный": "3DFF7A",
              "Красный": "FF4040", "Голубой": "35C8FF", "Белый": "FFFFFF"}
SUB_FONTS = ["Arial", "Impact", "Verdana", "Segoe UI", "Tahoma", "Inter", "DejaVu Sans", "Liberation Sans", "Carlito"]
KK_LETTERS = "ӘәҒғҚқҢңӨөҰұҮүҺһІі"


def _has_kk(text):
    return any(c in KK_LETTERS for c in str(text))


def fonts_dir():
    """Папка fonts рядом с программой: там шрифты с казахскими буквами."""
    for p in (HERE / "fonts", Path(__file__).resolve().parent / "fonts"):
        if p.exists():
            return p
    return None


def sub_filter(ass_name):
    """Фильтр ffmpeg для субтитров; с папкой своих шрифтов, чтобы казахские буквы не терялись."""
    fd = fonts_dir()
    if fd is None:
        return f"subtitles={ass_name}"
    p = str(fd).replace("\\", "/").replace(":", "\\:").replace("'", "")
    return f"subtitles={ass_name}:fontsdir='{p}'"
SUB_STYLES = {"Классика": "classic", "Шортс: по словам": "shorts"}
FORMATS = {"16:9": (1920, 1080), "9:16": (1080, 1920)}
SFX_LIB = {"Без звука": "", "Дождь": "rain", "Ветер": "wind", "Гроза": "thunder",
           "Сердцебиение": "heartbeat", "Шаги": "footsteps", "Скрип двери": "creak",
           "Костёр": "fire", "Ночь, сверчки": "night", "Часы": "clock", "Стук в дверь": "knock",
           "Город": "city", "Волны": "waves"}
LOOKS = {"Без обработки": "", "Кино": "cinema", "Чёрно-белое": "bw", "Тёплый закат": "warm",
         "Холодная ночь": "cold", "Винтаж": "vintage", "Камера наблюдения": "cctv", "Видеокассета VHS": "vhs",
         "Бирюзовый и оранжевый": "tealorange", "Хоррор (серо-зелёный)": "horror", "Неон": "neon",
         "Закат над городом": "dusk", "Нуар жёсткий": "noir2", "Золотой час": "gold", "Токсичный зелёный": "toxic",
         "Комикс (яркий)": "comic"}
LOOK_FILTERS = {
    "cinema": "eq=contrast=1.1:saturation=1.08:gamma=0.97,"
              "colorbalance=rs=-0.04:bs=0.06:rh=0.06:bh=-0.05",
    "bw": "hue=s=0,eq=contrast=1.15",
    "warm": "eq=saturation=1.12,colorbalance=rs=0.08:gs=0.02:bs=-0.1:rm=0.05:bm=-0.05:"
            "rh=0.08:bh=-0.08",
    "cold": "eq=saturation=0.9,colorbalance=rs=-0.06:bs=0.1:rm=-0.04:bm=0.06:bh=0.05",
    "vintage": "curves=preset=vintage,eq=saturation=0.9",
    "cctv": "hue=s=0.12,eq=contrast=1.25:brightness=-0.05,noise=alls=10:allf=t,vignette=PI/4",
    "vhs": "eq=saturation=1.3:contrast=1.08,rgbashift=rh=3:bh=-3,noise=alls=14:allf=t+u",
    "tealorange": "colorbalance=rs=-0.12:bs=0.12:rh=0.14:bh=-0.12,eq=contrast=1.12:saturation=1.2",
    "horror": "eq=saturation=0.5:contrast=1.2:brightness=-0.06,colorbalance=gs=0.06",
    "neon": "eq=saturation=1.6:contrast=1.15",
    "dusk": "colorbalance=rs=0.1:bs=0.08:rh=0.06,eq=saturation=1.15",
    "noir2": "hue=s=0,eq=contrast=1.35:brightness=-0.04",
    "gold": "colorbalance=rs=0.1:gs=0.05:bs=-0.12,eq=saturation=1.2",
    "toxic": "colorbalance=gs=0.12:rs=-0.05,eq=saturation=1.3",
    "comic": "eq=saturation=1.8:contrast=1.3",
}
MUSIC_LIB = {"Без музыки": "", "Тревога": "tension.mp3", "Эпика": "epic.mp3",
             "Грусть": "sad.mp3", "Тайна": "mystery.mp3", "Спокойствие": "calm.mp3"}
EFFECTS = ["zoom in", "zoom out", "pan right", "pan left", "pan up", "pan down", "none",
           "punch", "handheld", "dolly", "swing", "whip", "rise", "pulse"]
EFFECT_LABELS = {"zoom in": "Наезд", "zoom out": "Отъезд", "pan right": "Панорама вправо",
                 "pan left": "Панорама влево", "pan up": "Панорама вверх",
                 "pan down": "Панорама вниз", "none": "Статика",
                 "punch": "Наезд-удар (резкий)", "handheld": "С рук, дрожит", "dolly": "Долли: наезд и дрейф",
                 "swing": "Качели (влево-вправо)", "whip": "Резкая панорама", "rise": "Подъём вверх с наездом",
                 "pulse": "Пульс (дыхание кадра)"}
EFFECT_CYCLE = ["zoom in", "pan right", "zoom out", "pan left", "zoom in", "pan up",
                "zoom out", "pan down"]
# названия по-русски, сами промпты (то, что уходит в ИИ) по-английски
IDEAS = {
    "Криминал": "Create a gripping true-crime style story about a small-town American "
                "sheriff in rural Texas who opens an abandoned barn during a storm and "
                "finds a secret that changes his life. Strong hook, rising tension, "
                "shocking twist, satisfying ending.",
    "Мистика": "A mysterious story about a night-shift radio host in a quiet Midwest town "
               "who receives a call from a voice predicting tomorrow's events. Eerie, "
               "cinematic, twist ending.",
    "Выживание": "A survival story about two hikers lost in the Colorado Rockies in a "
                 "sudden blizzard, forced to rely on each other to make it out alive. "
                 "Emotional, tense, hopeful ending.",
    "Тачки": "A cinematic story about a young driver in a green BMW M4 cruising through "
             "a neon-lit city at night while a mysterious car follows him. The car is "
             "always the same metallic green BMW M4 coupe in every scene.",
    "История": "A dramatic story from world history about one little-known turning point that "
               "changed an entire nation, told through the eyes of an ordinary person who "
               "lived through it. Suspenseful, human, with a shocking final twist.",
    "Мотивация": "An emotional motivational story about a broke young man who lost everything "
                 "and, step by step, rebuilt his life through discipline. Powerful quotes, a "
                 "dark low point, and a triumphant ending.",
    "Племена": "A gripping documentary-style story about how the first ancient tribes appeared: "
               "small groups of early humans learning fire, hunting together, sharing food and "
               "joining under a wise leader. Epic and mysterious tone. Main characters: a young "
               "hunter with a braided beard in animal furs and an old elder with white hair and "
               "a bone staff.",
    "Космос": "A thrilling sci-fi story about a small crew on a deep-space mission who discover a "
              "silent derelict ship with a terrifying secret. Tense, claustrophobic tone. "
              "Main characters: a calm female captain in a worn orange suit and a young nervous engineer.",
    "Ужасы": "A creepy horror story told like a campfire tale: a family moves into an old house in "
             "a foggy village and strange knocks begin every night at 3 AM. Slow dread, a shocking "
             "twist. Main characters: a tired father with a beard and his curious little daughter.",
    "Детектив": "A clever detective story: a sharp investigator in a long coat solves a locked-room "
                "theft at a rich man's mansion, following small clues to an unexpected culprit. "
                "Noir mood, twist at the end.",
    "Мифы": "A grand mythology tale of an ancient hero who defies the gods to save his village, "
            "facing a monster and a final cruel choice. Epic narrator tone. Main characters: a "
            "muscular young hero with a bronze spear and a wise oracle woman in white robes.",
    "Бизнес": "An inspiring true-style business story: a broke founder with a crazy idea builds a "
              "company in a garage, almost goes bankrupt, then wins. Include real struggles and a "
              "turning point. Main character: a determined young man in a hoodie.",
    "Животные": "A heartwarming adventure of a lost dog crossing a harsh winter landscape to find "
                "its family, meeting helpers and dangers on the way. Emotional, gentle tone.",
    "Технологии": "A thought-provoking near-future story about an AI assistant that begins to "
                  "understand human feelings, and the engineer who must decide whether to switch "
                  "it off. Calm, philosophical tone.",
    "Путешествие": "An epic travel adventure of two friends crossing mountains, deserts and cities "
                   "on an old motorbike, with funny mishaps and a heartfelt ending.",
    "Война": "A respectful, human story from a historical war: a young soldier, a letter to his "
             "mother, and one night that changed his life. Somber, emotional tone, no gore.",
    "Пираты": "A swashbuckling pirate story: a young sailor finds a torn treasure map, joins a "
              "legendary captain, and survives a storm and betrayal. Adventurous tone.",
    "Сказка": "A magical fairy tale for the whole family: a brave girl enters an enchanted forest, "
              "befriends a talking fox, and outsmarts a grumpy dragon. Warm, wondrous tone.",
    "Спорт": "A powerful sports underdog story: a boy from a poor neighborhood trains in secret, "
             "loses, falls, and rises to win a major final. Motivational tone.",
    "Постапокалипсис": "A post-apocalyptic survival story: a lone traveler with a gas mask crosses a "
                       "ruined city to deliver a seed bag to a hidden settlement. Bleak but hopeful.",
    "Загадки мира": "A documentary-style mystery about an unexplained historic event, presenting "
                    "theories one by one with cliffhangers, ending with the most chilling theory.",
}
OUT_ROOT = Path.home() / "StoryVideoAI"
CUR = {"folder": None}
_ulock = threading.Lock()


def spend(usd, what):
    """Записывает примерный расход в ~/StoryVideoAI/usage.json (никогда не падает)."""
    try:
        with _ulock:
            OUT_ROOT.mkdir(parents=True, exist_ok=True)
            f = OUT_ROOT / "usage.json"
            try:
                rows = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                rows = []
            rows.append({"t": time.time(), "usd": round(float(usd), 5), "what": what,
                         "project": CUR["folder"].name if CUR["folder"] else ""})
            f.write_text(json.dumps(rows), encoding="utf-8")
    except Exception:
        pass


def spent(project=None, month=False):
    try:
        rows = json.loads((OUT_ROOT / "usage.json").read_text(encoding="utf-8"))
    except Exception:
        return 0.0
    now = time.localtime()
    tot = 0.0
    for r in rows:
        if project is not None and r.get("project") != project:
            continue
        if month:
            lt = time.localtime(r["t"])
            if (lt.tm_year, lt.tm_mon) != (now.tm_year, now.tm_mon):
                continue
        tot += r["usd"]
    return tot


# ---- лицензия: подписанные ключи Ed25519, проверка по открытому ключу
LICENSE_PUB = "V9QqUVO1nsE0sZg3m1pdvk4KGRJqbBeKwT2-MJMPotA"
TRIAL_VIDEOS = 2
NBS_VERSION = "8.13.0"
RAIL = "#0A0A0B"
RAIL_LINE = "#222226"
PREMIUM = False          # станет True, если рядом лежит premium_pack.py (версия ПРЕМИУМ)
CONTACT_TEXT = "Чтобы получить ключ, отправьте код компьютера продавцу программы (NBS SOFT)."


def machine_code():
    raw = f"{uuid.getnode()}|{platform.node()}|{platform.machine()}"
    h = hashlib.sha256(raw.encode()).hexdigest()[:16].upper()
    return "-".join(h[i:i + 4] for i in range(0, 16, 4))


def _b64d(t):
    return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))


def verify_license(key, mcode=None):
    """-> (ok, инфо или текст ошибки)."""
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        key = "".join(key.split())
        if not key.startswith("NBS-") or "." not in key:
            return False, "Неверный формат ключа"
        body, sig = key[4:].split(".", 1)
        Ed25519PublicKey.from_public_bytes(_b64d(LICENSE_PUB)).verify(_b64d(sig), body.encode())
        info = json.loads(_b64d(body).decode("utf-8"))
        if info.get("m") not in ("*", mcode or machine_code()):
            return False, "Ключ выдан для другого компьютера"
        exp = info.get("e")
        if exp and datetime.date.today() > datetime.date.fromisoformat(exp):
            return False, f"Срок лицензии истёк {exp}"
        return True, info
    except ImportError:
        return False, "Не установлена библиотека cryptography (pip install cryptography)"
    except Exception:
        return False, "Ключ не прошёл проверку"


def app_settings():
    try:
        return json.loads((OUT_ROOT / "app_settings.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_app_settings(**kw):
    try:
        d = app_settings()
        d.update(kw)
        OUT_ROOT.mkdir(parents=True, exist_ok=True)
        (OUT_ROOT / "app_settings.json").write_text(json.dumps(d, ensure_ascii=False),
                                                    encoding="utf-8")
    except Exception:
        pass


KEY_NAMES = ("akey", "okey", "fkey", "lkey", "gkey", "ekey")


def _key_mask():
    seed = "NBS-SOFT|" + str(uuid.getnode()) + "|" + str(Path.home())
    return hashlib.sha256(seed.encode("utf-8")).digest()


def _key_pack(text):
    m = _key_mask()
    raw = text.encode("utf-8")
    return base64.urlsafe_b64encode(bytes(b ^ m[i % len(m)] for i, b in enumerate(raw))).decode()


def _key_unpack(text):
    m = _key_mask()
    raw = base64.urlsafe_b64decode(text.encode())
    return bytes(b ^ m[i % len(m)] for i, b in enumerate(raw)).decode("utf-8")


def load_keys():
    """Сохранённые ключи API: {имя: ключ}. Файл привязан к этому компьютеру."""
    try:
        d = json.loads((OUT_ROOT / "keys.json").read_text(encoding="utf-8"))
        return {k: _key_unpack(v) for k, v in d.items() if k in KEY_NAMES and v}
    except Exception:
        return {}


def save_keys(keys):
    f = OUT_ROOT / "keys.json"
    try:
        keys = {k: v.strip() for k, v in keys.items() if k in KEY_NAMES and v and v.strip()}
        if not keys:
            if f.exists():
                f.unlink()
            return
        OUT_ROOT.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({k: _key_pack(v) for k, v in keys.items()}), encoding="utf-8")
        try:
            os.chmod(f, 0o600)
        except Exception:
            pass
    except Exception:
        pass


def lic_files():
    return OUT_ROOT / "license.json", OUT_ROOT / "trial.json"


LICENSE_REQUIRED = False   # True: включить пробную версию и ключи активации (для продажи)


def lic_status():
    """-> (licensed, текст, осталось пробных)."""
    if not LICENSE_REQUIRED:
        return True, "", 999
    lf, tf = lic_files()
    try:
        key = json.loads(lf.read_text(encoding="utf-8")).get("key", "")
    except Exception:
        key = ""
    if key:
        ok, info = verify_license(key)
        if ok:
            return True, f"Лицензия: {info.get('n') or 'активна'}", 999
    try:
        used = int(json.loads(tf.read_text(encoding="utf-8")).get("used", 0))
    except Exception:
        used = 0
    left = max(TRIAL_VIDEOS - used, 0)
    return False, f"Пробная версия: осталось видео {left}", left


def trial_use():
    if not LICENSE_REQUIRED:
        return
    lf, tf = lic_files()
    try:
        used = int(json.loads(tf.read_text(encoding="utf-8")).get("used", 0))
    except Exception:
        used = 0
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    tf.write_text(json.dumps({"used": used + 1}), encoding="utf-8")


def activate_license(key):
    ok, info = verify_license(key)
    if ok:
        OUT_ROOT.mkdir(parents=True, exist_ok=True)
        lic_files()[0].write_text(json.dumps({"key": "".join(key.split())}), encoding="utf-8")
    return ok, info
FAL_BASE = "https://queue.fal.run"
FAL_MODEL = "fal-ai/kling-video/v2.5-turbo/pro/image-to-video"
AI_CLIP_SEC = 5
AI_PRICE_PER_SEC = 0.07
MOTION_SUFFIX = ("Natural realistic motion, subtle cinematic camera movement, "
                 "keep the same characters, faces and style.")

def system_prompt(lang_name, pace="calm"):
    if pace == "dynamic":
        narr = (f"ONE short spoken sentence (6-16 words) in natural {lang_name}, so the picture "
                "changes roughly every 4-6 seconds in sync with the voice")
    else:
        narr = f"2-4 spoken sentences in natural {lang_name}"
    return f"""You are a top YouTube storytelling scriptwriter for a {lang_name}-speaking audience.
Return ONLY valid JSON (no markdown) with this shape:
{{"title": str, "description": str, "tags": [str],
 "thumb_text": "2-4 word shocking hook for the YouTube thumbnail, ALL CAPS",
 "style": "one sentence visual style applied to EVERY image (art style, palette, lighting)",
 "characters": [{{"name": "short first name", "description": "fixed visual description in English (age, face, hair, clothes)", "gender": "male or female"}}],
  (1 to 6 recurring characters INCLUDING creatures and groups that appear on screen, e.g. a zombie, a zombie horde, a villain, a dog; use the SAME names everywhere; every character that is visible in some scene must be here)
 "scenes": [{{"narration": "{narr}",
             "chapter": "2-4 word chapter title",
             "cast": ["names of ALL characters and creatures visible in this scene (include zombies, enemies, side characters), may be empty"],
             "key": "true for the ~25% most visual, action-heavy scenes (motion, crowds, weather, chases) that deserve an animated clip, otherwise false",
             "mood": "how the narrator should sound, ONE of: neutral, whisper, tense, epic, sad, excited, calm (vary it along the story arc)",
             "hl": "1-2 key words copied EXACTLY from this narration to highlight in the subtitles (a number, a threat, the key object), may be empty",
             "hit": "true for 1-3 shocking turning-point scenes where a silent pause and a deep impact hit fit before the line, otherwise false",
             "sfx": "ambient sound for this scene, ONE of: none, rain, wind, thunder, heartbeat, footsteps, creak, fire, night, clock, knock, city, waves",
             "image_prompt": "detailed visual description of this frame, no text in image"}}]}}
Language rules: title, description, tags, thumb_text, narration and chapter are written in {lang_name}.
style, characters and image_prompt are ALWAYS written in English.
Dialogue: in about a third of the scenes include short spoken lines. Put each spoken line on its
own line inside narration as `Name: words` using the exact character name; narrator text goes on
the other lines (no prefix).
Rules: exactly the requested number of scenes; strong hook in scene 1; rising tension;
satisfying ending; narration must flow as one continuous story."""


# ---------------------------------------------------------------- вспомогательное
_FFCHK = {}      # проверка FFmpeg запускается один раз за сеанс


def _run_once(cmd, cwd=None):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=cwd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def run(cmd, cwd=None):
    r = _run_once(cmd, cwd)
    if r.returncode != 0 and str(cmd[0]) in ("ffmpeg", "ffprobe") and not (r.stderr or "").strip():
        # ffmpeg упал, ничего не написав: так бывает, когда сборка не подходит к этой Windows (7/8)
        try:
            import ffmpeg_fix as FX
            if FX.works() is False and FX.repair(OUT_ROOT, lambda m: None):
                r = _run_once(cmd, cwd)
        except Exception:
            pass
    if r.returncode != 0:
        lines = [x.strip() for x in (r.stderr or "").splitlines() if x.strip()]
        why = lines[-1][:200] if lines else ""
        if not why:
            why = (f"программа закрылась с кодом {r.returncode}: эта сборка FFmpeg не подходит к вашей Windows. "
                   f"Перезапустите программу — она скачает версию для Windows 7/8/10/11")
        raise RuntimeError(f"{cmd[0]} не сработал: {why}\n{(r.stderr or '')[-1500:]}")
    return r.stdout


def audio_duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", path])
    return float(out.strip())


def new_scene(narration="", prompt=""):
    return {"id": uuid.uuid4().hex[:8], "narration": narration, "image_prompt": prompt,
            "effect": "zoom in", "duration": 0, "audio_dirty": False, "clip_key": "",
            "chapter": "", "sfx": ""}


def save_project(folder, proj):
    (folder / "project.json").write_text(
        json.dumps(proj, ensure_ascii=False, indent=2), encoding="utf-8")


def write_meta(folder, proj):
    (folder / "youtube_meta.txt").write_text(
        f"TITLE:\n{proj.get('title')}\n\nDESCRIPTION:\n{proj.get('description')}\n\n"
        f"TAGS:\n{', '.join(proj.get('tags', []))}\n", encoding="utf-8")


def migrate_cast(proj):
    """Список героев проекта. Старые проекты (один герой) переносятся сюда сами."""
    if "cast" not in proj:
        cast = []
        txt = proj.get("characters")
        if isinstance(txt, str) and txt.strip():
            c = proj.get("character") or {}
            cast.append({"id": "h1", "name": c.get("name") or "Hero", "description": txt.strip(),
                         "gender": "", "image": c.get("image", ""),
                         "enabled": c.get("enabled", True), "voice": ""})
        proj["cast"] = cast
    for c in proj["cast"]:
        c.setdefault("gender", "")
        c.setdefault("voice", "")
        c.setdefault("image", "")
        c.setdefault("enabled", True)
    return proj["cast"]


def scene_heroes(proj, scene):
    """Герои, которые есть в кадре этой сцены."""
    cast = migrate_cast(proj)
    if "cast" in scene:
        ids = scene["cast"]
    elif scene.get("no_char"):
        ids = []
    else:
        ids = [c["id"] for c in cast]
    return [c for c in cast if c["id"] in ids and c["enabled"]]


def char_refs(folder, proj, scene):
    """Эталонные образы героев сцены (только существующие файлы)."""
    out = []
    for h in scene_heroes(proj, scene):
        if h["image"] and (Path(folder) / h["image"]).exists():
            out.append((h, Path(folder) / h["image"]))
    return out


def build_prompt(proj, scene, with_ref=False):
    heroes = scene_heroes(proj, scene)
    parts = [f"{proj.get('style', '')}."]
    if heroes:
        who = " ".join(f"{h['name']}: {h['description']}." for h in heroes)
        parts.append(f"Characters in this scene (each must look identical in every scene): {who}")
    if with_ref and heroes:
        names = [h["name"] for h in heroes if h["image"]]
        if names:
            parts.append(f"Reference images are attached in this order: {', '.join(names)}. "
                         "Each character must keep exactly the same face, hair, body and "
                         "clothes as in their reference image.")
    parts.append(f"Scene: {scene['image_prompt']}. Keep the main subject near the center of "
                 "the frame. No text, no captions, no watermark.")
    return " ".join(parts)


def parse_lines(narration, cast):
    """Текст сцены -> [(герой или None, реплика)]. «Имя: слова» это речь героя, в начале строки или после точки."""
    names = {c["name"].strip().lower(): c for c in cast if c.get("name")}
    alt = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    rx = re.compile(r"(?:^|(?<=[.!?…»”\"]\s))(" + alt + r")\s*[:：]\s*", re.I) if alt else None
    out = []
    for line in narration.splitlines():
        line = line.strip()
        if not line:
            continue
        ms = list(rx.finditer(line)) if rx else []
        if not ms:
            out.append((None, line))
            continue
        if ms[0].start() > 0 and line[:ms[0].start()].strip():
            out.append((None, line[:ms[0].start()].strip()))
        for k, m in enumerate(ms):
            end = ms[k + 1].start() if k + 1 < len(ms) else len(line)
            txt = line[m.end():end].strip()
            if txt:
                out.append((names[m.group(1).strip().lower()], txt))
    return out


def plain_text(narration, cast):
    return " ".join(t for _, t in parse_lines(narration, cast))


def generate_script(api_key, topic, n, lang_name="American English", style=None, tone="",
                    pace="calm"):
    client = anthropic.Anthropic(api_key=api_key)
    ask = f"Number of scenes: {n}\nStory idea / request:\n{topic}"
    if tone:
        ask += f"\nGenre and tone guidance: {tone}"
    if style:
        ask += f"\nVisual style (copy it into the style field): {style}"
    mt = min(16000, 5000 + n * 500)
    last = None
    for attempt in range(3):
        msg = client.messages.create(
            model=CLAUDE_MODEL, max_tokens=mt, system=system_prompt(lang_name, pace),
            messages=[{"role": "user", "content": ask}])
        try:
            u = msg.usage
            spend(u.input_tokens * CLAUDE_IN_PER_TOKEN + u.output_tokens * CLAUDE_OUT_PER_TOKEN,
                  "сценарий")
        except Exception:
            spend(0.05, "сценарий")
        text = "".join(b.text for b in msg.content if b.type == "text").strip()
        text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
        try:
            data = parse_json_text(text)
        except ValueError as e:
            last = e
            cut = getattr(msg, "stop_reason", "") == "max_tokens"
            if cut and mt < 16000:
                mt = 16000          # ответ оборвался: даём больше места и пробуем снова
            continue                # иначе просто просим ещё раз
        if not isinstance(data, dict) or not data.get("scenes"):
            raise ValueError("Claude не вернул ни одной сцены")
        return data
    raise ValueError("Claude вернул неполный ответ. Попробуйте ещё раз или уменьшите число "
                     f"сцен ({str(last)[:80]})")


def make_image(client, prompt, path, ref=None, log=None, size="1536x1024"):
    """Рисует кадр. Если есть эталоны героев (путь или список путей), рисует по ним."""
    refs = [ref] if isinstance(ref, (str, Path)) else list(ref or [])
    res = None
    for attempt in ([refs, refs[:1]] if len(refs) > 1 else [refs]):
        if not attempt:
            break
        files = []
        try:
            files = [open(r, "rb") for r in attempt]
            res = client.images.edit(model=IMAGE_MODEL, image=files if len(files) > 1 else files[0],
                                     prompt=prompt, size=size, quality=IMAGE_QUALITY, n=1)
            break
        except Exception as e:
            if log:
                log(f"Эталон героя не принят ({str(e)[:90]})")
            res = None
        finally:
            for f in files:
                f.close()
    if res is None:
        res = client.images.generate(model=IMAGE_MODEL, prompt=prompt, size=size,
                                     quality=IMAGE_QUALITY, n=1)
    path.write_bytes(base64.b64decode(res.data[0].b64_json))
    spend(IMAGE_PRICES.get((IMAGE_MODEL, IMAGE_QUALITY), 0.02), "картинка")


def make_character(client, proj, path, hero=None):
    """Эталонный портрет героя: нейтральный фон, виден по пояс, единый стиль."""
    cast = migrate_cast(proj)
    hero = hero or (cast[0] if cast else {"description": ""})
    prompt = (f"{proj.get('style', '')}. Character reference portrait, waist-up, facing the "
              f"camera, neutral plain background, clear detailed face, consistent outfit. "
              f"{hero.get('description', '')}. No text, no captions, no watermark.")
    res = client.images.generate(model=IMAGE_MODEL, prompt=prompt, size="1024x1024",
                                 quality=IMAGE_QUALITY, n=1)
    path.write_bytes(base64.b64decode(res.data[0].b64_json))
    spend(IMAGE_PRICES.get((IMAGE_MODEL, IMAGE_QUALITY), 0.02) * 0.6, "образ героя")


# качество оживления: (модель fal.ai, цена за клип). Цены fal.ai, могут меняться
AI_QUALITY = {"eco": ("fal-ai/wan/v2.2-5b/image-to-video", 0.15),
              "std": (FAL_MODEL, AI_CLIP_SEC * AI_PRICE_PER_SEC)}
AI_QUALITY_LABELS = {"Эконом (~$0.15 за сцену)": "eco", "Стандарт (~$0.35 за сцену)": "std"}


def ai_clip_cost(n, quality="std"):
    return f"~${n * AI_QUALITY.get(quality, AI_QUALITY['std'])[1]:.2f}"


def fal_call(key, method, url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Key {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"fal.ai {e.code}: {e.read().decode('utf-8', 'ignore')[:300]}")


def make_ai_video(key, img_path, motion, out_path, log=None, timeout=900, quality="std"):
    """Оживляет картинку (fal.ai, Kling image-to-video). Результат: клип 5 с + обратный ход."""
    im = Image.open(img_path).convert("RGB")
    w, h = im.size
    th = int(w * 9 / 16)
    top = max((h - th) // 2, 0)
    im = im.crop((0, top, w, top + th)) if th < h else im
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    model, price = AI_QUALITY.get(quality, AI_QUALITY["std"])
    body = {"prompt": f"{motion.strip()} {MOTION_SUFFIX}".strip(), "image_url": uri}
    if quality != "eco":
        body.update({"duration": str(AI_CLIP_SEC),
                     "negative_prompt": "blur, distort, low quality, text, watermark, "
                                        "morphing faces"})
    job = fal_call(key, "POST", f"{FAL_BASE}/{model}", body)
    t0 = time.time()
    while True:
        st = fal_call(key, "GET", job["status_url"])
        if st.get("status") == "COMPLETED":
            break
        if time.time() - t0 > timeout:
            raise RuntimeError("fal.ai: превышено время ожидания видео")
        time.sleep(4)
    res = fal_call(key, "GET", job["response_url"])
    url = res["video"]["url"]
    raw = out_path.with_name(out_path.stem + "_raw.mp4")
    urllib.request.urlretrieve(url, raw)
    # вперёд и назад: клип можно растянуть на длинную озвучку без рывка
    run(["ffmpeg", "-y", "-i", raw, "-filter_complex",
         "[0:v]split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1[v]", "-map", "[v]", "-an",
         "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", out_path])
    raw.unlink(missing_ok=True)
    spend(price, "живой кадр")


LIPSYNC_MODEL = "veed/fabric-1.0"
LIPSYNC_PRICE_SEC = 0.08        # 480p, ориентировочно: цена зависит от тарифа fal.ai
LIPSYNC_MAX_SEC = 60


def make_lipsync(key, img_path, audio_path, out_path, log=None, timeout=1500):
    """Говорящий герой: картинка + озвучка -> видео, где губы двигаются под голос (fal.ai)."""
    secs = audio_duration(audio_path)
    if secs > LIPSYNC_MAX_SEC:
        raise RuntimeError(f"Реплика {secs:.0f} с, максимум для говорящего кадра "
                           f"{LIPSYNC_MAX_SEC} с. Разбейте сцену на части.")
    im = Image.open(img_path).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    auri = "data:audio/mpeg;base64," + base64.b64encode(Path(audio_path).read_bytes()).decode()
    job = fal_call(key, "POST", f"{FAL_BASE}/{LIPSYNC_MODEL}",
                   {"image_url": uri, "audio_url": auri, "resolution": "480p"})
    t0 = time.time()
    while True:
        st = fal_call(key, "GET", job["status_url"])
        if st.get("status") == "COMPLETED":
            break
        if time.time() - t0 > timeout:
            raise RuntimeError("fal.ai: превышено время ожидания говорящего кадра")
        time.sleep(5)
    res = fal_call(key, "GET", job["response_url"])
    raw = Path(out_path).with_name(Path(out_path).stem + "_raw.mp4")
    urllib.request.urlretrieve(res["video"]["url"], raw)
    run(["ffmpeg", "-y", "-i", raw, "-an", "-c:v", "libx264", "-preset", "veryfast",
         "-pix_fmt", "yuv420p", "-r", "30", out_path])
    raw.unlink(missing_ok=True)
    spend(LIPSYNC_PRICE_SEC * secs, "говорящий кадр")


def lipsync_cost(seconds):
    return f"~${LIPSYNC_PRICE_SEC * seconds:.2f}"


AI_MUSIC_MODEL = "fal-ai/stable-audio-25/text-to-audio"
AI_MUSIC_PRICE = 0.20
AI_MOODS = {"Тревога": "tense suspenseful cinematic underscore, low drones, pulsing strings",
            "Эпика": "epic cinematic orchestral, big drums, heroic brass, rising energy",
            "Грусть": "sad emotional piano and soft strings, slow, melancholic",
            "Тайна": "mysterious dark ambient, eerie pads, distant echoes, slow",
            "Спокойствие": "calm peaceful ambient, soft pads, gentle, relaxing",
            "Приключение": "adventurous uplifting orchestral, light percussion, wonder",
            "Хоррор": "horror ambient, unsettling dissonant textures, sparse hits"}


def make_ai_music(key, mood, story, seconds, out_path, log=None, timeout=600):
    """Свой трек под историю (fal.ai, Stable Audio). Только инструментал, без голоса."""
    base = AI_MOODS.get(mood, mood)
    prompt = (f"{base}. Instrumental background music for a narrated video about: "
              f"{story[:160]}. No vocals, no lyrics, seamless loop, steady mix.")
    fal_audio(key, prompt, seconds, out_path, timeout)


MOTION_SYSTEM = ("You write motion prompts for image-to-video AI models (Kling, Wan). Reply with "
                 "plain English only. For each frame: 1-2 sentences describing the subject's "
                 "movement and ONE slow camera move, keeping faces and proportions stable. No "
                 "cuts, no scene changes, no text, no morphing, no crowds moving fast.")


def motion_prompts(akey, items, style=""):
    """items: [{'image_prompt','narration','hint'}] -> список English-промптов движения.
    hint (любой язык, напр. «Дэйл бежит») выполняется точно, остальное Claude придумывает сам."""
    out = [""] * len(items)
    for a in range(0, len(items), 15):
        chunk = items[a:a + 15]
        rows = [{"i": k, "image": c.get("image_prompt", "")[:400],
                 "narration": c.get("narration", "")[:300], "wish": c.get("hint", "")}
                for k, c in enumerate(chunk)]
        txt = claude_text(
            akey, MOTION_SYSTEM + " Return ONLY JSON.",
            f"Visual style: {style}\nFrames:\n{json.dumps(rows, ensure_ascii=False)}\n"
            "If 'wish' is not empty, follow it exactly (translate and expand it into a proper "
            'motion prompt). JSON: {"prompts": [str]} with one prompt per frame, same order.',
            3000, "движение")
        pr = parse_json_text(txt).get("prompts", [])
        for k in range(len(chunk)):
            if k < len(pr) and str(pr[k]).strip():
                out[a + k] = str(pr[k]).strip()
    return out


def fal_audio(key, prompt, seconds, out_path, timeout=600, min_secs=30, price=None):
    secs = int(max(min_secs, min(seconds, 190)))
    job = fal_call(key, "POST", f"{FAL_BASE}/{AI_MUSIC_MODEL}", {
        "prompt": prompt, "seconds_total": secs, "num_inference_steps": 8,
        "guidance_scale": 1})
    t0 = time.time()
    while True:
        st = fal_call(key, "GET", job["status_url"])
        if st.get("status") == "COMPLETED":
            break
        if time.time() - t0 > timeout:
            raise RuntimeError("fal.ai: превышено время ожидания музыки")
        time.sleep(3)
    res = fal_call(key, "GET", job["response_url"])
    au = res.get("audio")
    url = au.get("url") if isinstance(au, dict) else au
    if not url:
        raise RuntimeError("fal.ai: в ответе нет аудио")
    raw = out_path.with_name(out_path.stem + "_raw")
    urllib.request.urlretrieve(url, raw)
    run(["ffmpeg", "-y", "-i", raw, "-ar", "44100", "-ac", "2", "-b:a", "160k", out_path])
    raw.unlink(missing_ok=True)
    spend(price if price is not None else AI_MUSIC_PRICE,
          "звук ИИ" if min_secs < 30 else "музыка ИИ")


def ai_path(folder, scene):
    return Path(folder) / "scenes" / f"{scene['id']}.ai.mp4"


def has_ai(folder, scene):
    return bool(scene.get("ai")) and ai_path(folder, scene).exists()


# ---------------------------------------------------------------- 2D-мультфильм (свои персонажи, бесплатно)
try:
    import anim2d
except Exception:                    # модуль не найден: кнопки 2D сообщат об этом
    anim2d = None


def _talkers(narration, cast):
    """Герои, которые говорят большую часть сцены («Имя: слова»). Только им двигается рот."""
    lines = parse_lines(narration, cast)
    tot = sum(len(t.split()) for _, t in lines) or 1
    cnt = {}
    for h, t in lines:
        if h:
            k = h["name"].strip().lower()
            cnt[k] = cnt.get(k, 0) + len(t.split())
    return {k for k, v in cnt.items() if v / float(tot) >= 0.55}


def make_2d_scenes(folder, proj, scenes, akey, vertical=False, log=None, okey=None, aibg=False):
    """2D-мультфильм для сцен: Claude планирует анимацию, программа рисует. Клип ложится в слот «живого кадра»,
    поэтому субтитры, звуки, инфографика и склейка работают как обычно. Платных сервисов картинок не нужно."""
    import zlib
    if anim2d is None:
        raise RuntimeError("не найден модуль anim2d.py рядом с программой")
    d = Path(folder) / "scenes"
    cast = migrate_cast(proj)
    heroes = [c for c in cast if c.get("enabled", True)]
    lang = LANGS.get(proj.get("lang"), LANGS["Английский (США)"])[0]
    texts = [plain_text(s["narration"], cast) or s["narration"] for s in scenes]
    anim2d._AIBG["on"] = bool(aibg)
    anim2d._CHARSTYLE["default"] = proj.get("charstyle") or ""
    apply_world(proj)
    anim2d.reset_names()
    anim2d._REF["text"] = proj.get("ref2d") or ""
    if akey:
        specs = anim2d.plan_specs(lambda sy, us: claude_text(akey, sy, us, 12000, "2D-анимация"),
                                  texts, heroes, lang, proj.get("style") or "", log=log)
    else:
        specs = [None] * len(scenes)
        if log:
            log("Нет ключа Claude: использую простую анимацию")
    normed = []
    for i, (s, spec) in enumerate(zip(scenes, specs)):
        hs = scene_heroes(proj, s) or heroes
        normed.append(anim2d.norm_spec(with_outfit(spec or anim2d.auto_spec(texts[i], hs, i), s), heroes, texts[i], i, vertical))
    if aibg:
        if log:
            log("ИИ рисует фоны под действие…")
        ai_backgrounds(folder, normed, okey, log, vertical, texts)
    for i, (s, spec) in enumerate(zip(scenes, normed)):
        sid, txt = s["id"], texts[i]
        aud = d / f"{sid}.mp3"
        dur = scene_len(folder, s) + 0.8
        lines_ = parse_lines(s["narration"], cast)
        wins = anim2d.line_windows([((h["name"] if h else ""), t_) for h, t_ in lines_], max(0.5, dur - 0.8))
        spec["talkwin"] = wins if wins else None
        if not wins:
            spec.pop("talkwin", None)
        if log:
            log(f"2D-мультфильм: сцена {i + 1} из {len(scenes)}")
        anim2d.render_scene(spec, ai_path(folder, s), dur, aud if aud.exists() else None, vertical,
                            seed=zlib.crc32(sid.encode()) % 997)
        png = d / f"{sid}.png"
        if not png.exists() or s.get("anim2d_png"):        # своя картинка (OpenAI) не затирается
            anim2d.render_still(spec, png, t=min(1.6, dur * 0.4), dur=dur, vertical=vertical,
                                seed=zlib.crc32(sid.encode()) % 997)
            s["anim2d_png"] = True
        s["ai"], s["anim2d"], s["spec2d"], s["clip_key"] = True, True, spec, ""
    return len(scenes)


FEMALE_VOICES = ("Jenny", "Aria", "Ava", "Emma", "Michelle", "Sonia", "Libby", "Natasha", "Elvira", "Dalia",
                 "Elena", "Salome", "Katja", "Amala", "Denise", "Eloise", "Francisca", "Thalita",
                 "Svetlana", "Aigul", "Polina", "Emel", "Elsa", "Isabella", "Zofia", "Gadis")


def clean_tts_text(t):
    t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", t)
    t = re.sub(r"[\U00010000-\U0010FFFF]", "", t)       # эмодзи
    t = t.replace("\u2026", "...").replace("\u00a0", " ")
    return " ".join(t.split())


MOODS = {"Обычный": "", "Шёпот": "whisper", "Тревога": "tense", "Пафос": "epic",
         "Грусть": "sad", "Радость": "excited", "Спокойно": "calm",
         "Грубый, низкий": "rough", "Мрачный": "dark", "Злой": "angry",
         "Испуганный": "scared", "Слабый, дрожащий": "weak"}
# Microsoft-голоса: скорость, громкость, тон
MOOD_EDGE = {"whisper": ("-14%", "-35%", "-4Hz"), "tense": ("+4%", None, "-3Hz"),
             "epic": ("-6%", "+12%", "+2Hz"), "sad": ("-16%", "-8%", "-5Hz"),
             "excited": ("+12%", "+8%", "+4Hz"), "calm": ("-10%", "-10%", "-1Hz"),
             "rough": ("-8%", "+10%", "-22Hz"), "dark": ("-12%", "-4%", "-30Hz"),
             "angry": ("+6%", "+22%", "-8Hz"), "scared": ("+16%", None, "+14Hz"),
             "weak": ("-14%", "-28%", "+3Hz")}
# OpenAI-голоса понимают словесное описание
MOOD_AI = {"whisper": "Speak in a hushed, intimate whisper, slow and close to the microphone.",
           "tense": "Sound tense and anxious, with held breath and urgency building.",
           "epic": "Sound grand and powerful, like an epic movie trailer narrator.",
           "sad": "Sound sorrowful and heavy, slow, with a trembling softness.",
           "excited": "Sound thrilled and energetic, fast and bright.",
           "calm": "Sound calm, warm and soothing, unhurried.",
           "rough": "Use a rough, gravelly, deep and hard voice, like a tough old man; "
                    "blunt and heavy.",
           "dark": "Use a very low, dark, menacing voice; slow, ominous, with a cold edge.",
           "angry": "Sound angry and aggressive, loud and clipped, barely holding back rage.",
           "scared": "Sound terrified, breathless and shaky, fast with a higher pitch.",
           "weak": "Sound weak, exhausted and trembling, quiet and fragile."}


def tune_str(s):
    """Эмоция и темп/тон сцены в одной строке: «эмоция|темп%|тон Hz»."""
    mood = s.get("mood", "") or ""
    r, p = int(s.get("rate", 0) or 0), int(s.get("pitch", 0) or 0)
    return f"{mood}|{r}|{p}" if (r or p) else mood


def parse_tune(m):
    parts = (m or "").split("|")

    def num(i):
        try:
            return int(parts[i])
        except (IndexError, ValueError):
            return 0
    return parts[0], num(1), num(2)


def _pct(v):
    try:
        return int(str(v).replace("%", "").replace("Hz", "").replace("+", ""))
    except (TypeError, ValueError):
        return 0


def edge_params(mood_str):
    """Скорость, громкость и тон для голоса Microsoft с учётом эмоции и ручного темпа/тона."""
    mood, r, p = parse_tune(mood_str)
    er, ev, ep = MOOD_EDGE.get(mood, (None, None, None))
    rate = max(-55, min((_pct(er) if er else -3) + r, 70))
    hz = max(-50, min(_pct(ep) + p, 50)) if (ep or p) else None
    return f"{rate:+d}%", ev, (f"{hz:+d}Hz" if hz is not None else None)


def openai_say(okey, voice_name, text, path, mood=""):
    client = OpenAI(api_key=okey)
    mood, r, p = parse_tune(mood)
    style = MOOD_AI.get(mood) or ("Speak like a gripping documentary storyteller: warm, clear, "
                                  "natural pacing, with emotion at tense moments.")
    if p <= -8:
        style += " Make the voice deeper and lower-pitched."
    elif p >= 8:
        style += " Make the voice higher-pitched."
    if r >= 10:
        style += " Speak faster."
    elif r <= -10:
        style += " Speak slower."
    with client.audio.speech.with_streaming_response.create(
            model=TTS_MODEL, voice=voice_name, input=text, response_format="mp3",
            instructions=style) as resp:
        resp.stream_to_file(path)
    if r:                       # точный темп: ускоряем или замедляем готовую запись
        tmp = Path(path).with_name(Path(path).stem + "_t.mp3")
        run(["ffmpeg", "-y", "-i", path, "-filter:a", f"atempo={max(0.6, min(1 + r / 100, 1.7)):.3f}",
             tmp])
        os.replace(tmp, path)
    try:
        spend(audio_duration(path) / 60 * TTS_PRICE_PER_MIN, "озвучка OpenAI")
    except Exception:
        spend(len(text) / 900 * TTS_PRICE_PER_MIN, "озвучка OpenAI")


def edge_say(text, voice, path, rate, volume=None, pitch=None):
    Path(path).unlink(missing_ok=True)
    kw = {k: v for k, v in (("rate", rate), ("volume", volume), ("pitch", pitch)) if v}
    async def go():
        await asyncio.wait_for(edge_tts.Communicate(text, voice, **kw).save(str(path)), 40)
    try:
        asyncio.run(go())
    except asyncio.TimeoutError:
        raise RuntimeError("голос Microsoft не ответил за 40 секунд (проверьте интернет или VPN)")
    if not Path(path).exists() or Path(path).stat().st_size < 500:
        raise RuntimeError("пустой звук")


def edge_version():
    try:
        from importlib.metadata import version
        return version("edge-tts")
    except Exception:
        return "?"


def update_edge_tts():
    """Ставит свежий edge-tts (Microsoft время от времени меняет защиту, старые версии получают 403)."""
    if FROZEN:
        raise RuntimeError("В собранной программе голос обновляется вместе с программой: "
                           "соберите её заново (build_exe.bat) или возьмите новую версию.")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "edge-tts"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-400:] or r.stdout[-400:])
    return r.stdout[-200:]


def make_voice(text, voice, path, okey=None, log=None, mood="", strict=False):
    """Озвучка. Голос Microsoft: несколько попыток и запасной голос; если он молчит, берём OpenAI."""
    text = clean_tts_text(text)
    if not text:
        raise RuntimeError("Пустой текст для озвучки")
    if voice.startswith("lumean:"):
        lumean_speak(text, voice.split(":", 1)[1], path, log)
        return
    if voice.startswith("eleven:"):
        eleven_say(text, voice.split(":", 1)[1], path, log)
        return
    if voice.startswith("gemini:"):
        gemini_say(text, voice.split(":", 1)[1], path, log)
        return
    if voice.startswith("openai:"):
        if not okey:
            raise RuntimeError("Для голосов OpenAI нужен ключ OpenAI")
        openai_say(okey, voice.split(":", 1)[1], text, path, mood)
        return
    alts = []
    for _, (_n, _c, edge) in LANGS.items():
        if voice in edge.values():
            alts = [v for v in edge.values() if v != voice][:1]
    last = None
    er, ev, ep = edge_params(mood)
    if strict:
        # без подмены голоса и темпа: в одном видео везде один и тот же голос
        tries = [(voice, er, ev, ep), (voice, er, ev, ep), (voice, er, None, None), (voice, er, None, None),
                 (voice, None, None, None), (voice, None, None, None)]
        alts = []
    else:
        tries = [(voice, er, ev, ep), (voice, None, None, None)] + [(a, None, None, None) for a in alts]
    for n_try, (v, rate, vol, pit) in enumerate(tries):
        try:
            edge_say(text, v, path, rate, vol, pit)
            return
        except Exception as e:
            last = e
            time.sleep(1.0 + n_try)
    if okey and not strict:
        if log:
            log(f"Голос Microsoft не ответил ({type(last).__name__}: {str(last)[:160]}; "
                f"edge-tts {edge_version()}), озвучиваю голосом OpenAI (это немного платно)")
        openai_say(okey, "nova" if any(n in voice for n in FEMALE_VOICES) else "onyx", text, path,
                   mood)
        return
    raise RuntimeError(f"Голос Microsoft не ответил ({last}). Выберите голос OpenAI "
                       "(премиум) в списке голосов или проверьте интернет и VPN.")


def auto_voice(lang_label, gender, narrator, idx=0):
    """Подбирает герою голос: нужного пола и не такой, как у диктора."""
    vals = list(LANGS.get(lang_label, LANGS["Английский (США)"])[2].values())
    female = [v for v in vals if any(n in v for n in FEMALE_VOICES)]
    male = [v for v in vals if v not in female]
    pool = female if gender == "female" else male if gender == "male" else vals
    pool = [v for v in pool if v != narrator] or [v for v in vals if v != narrator] or vals
    return pool[idx % len(pool)]


def make_scene_voice(narration, voice, cast, path, okey=None, log=None, mood=""):
    """Озвучка сцены: диктор и герои разными голосами (строки «Имя: текст»)."""
    lines = parse_lines(narration, cast)
    if not any(h for h, _ in lines):
        make_voice(" ".join(t for _, t in lines) or narration, voice, path, okey, log, mood)
        return
    path = Path(path)
    parts = []
    try:
        for i, (h, t) in enumerate(lines):
            v = (h.get("voice") or voice) if h else voice
            sp = path.with_name(f"{path.stem}_seg{i}.mp3")
            make_voice(t, v, sp, okey, log, mood)
            parts.append(sp)
        ins = [x for sp in parts for x in ("-i", sp)]
        flt = ";".join(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,"
                       f"apad=pad_dur=0.18[a{i}]" for i in range(len(parts)))
        flt += ";" + "".join(f"[a{i}]" for i in range(len(parts))) + \
            f"concat=n={len(parts)}:v=0:a=1[a]"
        try:
            run(["ffmpeg", "-y", *ins, "-filter_complex", flt, "-map", "[a]", "-c:a", "libmp3lame",
                 "-b:a", "128k", path])
        except Exception as ex:
            if log:
                log(f"Склейка реплик через FFmpeg не удалась ({str(ex).splitlines()[0][:120]}), склеиваю напрямую")
            with open(path, "wb") as out:
                for sp in parts:
                    if sp.exists():
                        out.write(sp.read_bytes())
    finally:
        for sp in parts:
            sp.unlink(missing_ok=True)


SHOT_VARIANTS = ["wide establishing shot", "close-up on the main subject", "over-the-shoulder angle",
                 "low dramatic angle", "detail shot of an important object", "high angle view"]


def split_sentences(text, max_parts=6):
    """Текст сцены -> фразы (строки «Имя: слова» остаются репликами героя)."""
    parts = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^([^:：]{1,24}[:：])\s*(.+)$", line)
        pre, body = (m.group(1) + " ", m.group(2)) if m else ("", line)
        for x in re.split(r"(?<=[.!?…])\s+", body):
            x = x.strip()
            if not x:
                continue
            if parts and not pre and len(x.split()) < 4 and not parts[-1][0]:
                parts[-1] = ("", parts[-1][1] + " " + x)
            else:
                parts.append((pre, x))
    out = [pre + x for pre, x in parts]
    if len(out) > max_parts:
        k = len(out) / max_parts
        out = ["\n".join(out[int(i * k):int((i + 1) * k)]) for i in range(max_parts)]
    return out


BEAT_WORDS = 7                      # слов на один кадр в режиме «Экшен» (около 2-3 секунд речи)


def split_beats(text, max_words=BEAT_WORDS):
    """Режет текст на короткие куски по ~7 слов: каждый кусок станет отдельным действием."""
    out = []
    for part in split_sentences(text):
        words = part.split()
        if len(words) <= max_words + 2:
            out.append(part)
            continue
        n = -(-len(words) // max_words)
        size = -(-len(words) // n)
        out += [" ".join(words[i:i + size]) for i in range(0, len(words), size)]
    return out


def split_prompts(akey, scene, parts, style="", action=False):
    """Claude подбирает для каждой фразы свой кадр; при сбое берём варианты ракурсов."""
    fallback = [f"{scene['image_prompt']}, {SHOT_VARIANTS[i % len(SHOT_VARIANTS)]}"
                for i in range(len(parts))]
    if not akey:
        return fallback
    try:
        txt = claude_text(
            akey, "You are a storyboard artist. Return ONLY JSON.",
            f"Original frame: {scene['image_prompt']}\nVisual style: {style}\n"
            f"The narration of this frame is split into {len(parts)} consecutive lines. Write one "
            "English image prompt per line, showing exactly what that line says. Keep the same "
            "place, characters (same looks) and style; vary camera angle and subject focus. "
            + ("The lines are consecutive ACTION BEATS of one continuous scene: the same character "
               "does one clear new action in each frame (walks up, reaches, pours, turns, looks "
               "around in fear...), with a different pose and shot size every time, so that played "
               "one after another the frames feel like animation. " if action else "")
            + "No text in the image.\nLines:\n" + json.dumps(parts, ensure_ascii=False) +
            '\nJSON: {"prompts": [str]}', 2500 if action else 1500, "раскадровка")
        pr = [str(x) for x in parse_json_text(txt).get("prompts", [])]
        return pr if len(pr) == len(parts) else fallback
    except Exception:
        return fallback


MAX_FRAMES_DYNAMIC = 200


def expand_to_phrases(akey, scenes, style, log=None, max_frames=MAX_FRAMES_DYNAMIC, beats=False):
    """Каждая фраза сценария становится отдельным кадром со своим промптом картинки.
    Число кадров получается из самого текста. beats=True: ещё мельче, по ~7 слов (экшен)."""
    out = []
    for sc in scenes:
        parts = (split_beats if beats else split_sentences)(sc.get("narration", ""))
        if len(parts) < 2 or len(out) + len(parts) > max_frames:
            out.append(sc)
            continue
        prompts = split_prompts(akey, {"image_prompt": sc.get("image_prompt", "")}, parts, style,
                                action=beats)
        for k, (t, pr) in enumerate(zip(parts, prompts)):
            n = dict(sc)
            n["narration"], n["image_prompt"] = t, pr
            if k:
                n["chapter"], n["key"] = "", False
            out.append(n)
    return out


def split_scene(proj, folder, idx, akey, okey, voice, log=None):
    """Одна сцена -> несколько по фразам, у каждой своя картинка и озвучка."""
    log = log or (lambda m: None)
    sc = proj["scenes"][idx]
    parts = split_sentences(sc["narration"])
    if len(parts) < 2:
        return 1
    prompts = split_prompts(akey, sc, parts, proj.get("style", ""))
    cast = migrate_cast(proj)
    d = Path(folder) / "scenes"
    oa = OpenAI(api_key=okey)
    new = []
    for k, (t, pr) in enumerate(zip(parts, prompts)):
        if k == 0:
            n = sc
            n["narration"], n["audio_dirty"], n["clip_key"] = t, False, ""
        else:
            n = new_scene(t, pr)
            for key in ("sfx", "mood", "voice", "rate", "pitch", "cast", "no_char", "key"):
                if key in sc:
                    n[key] = sc[key]
            n["effect"] = EFFECT_CYCLE[(idx + k) % len(EFFECT_CYCLE)]
            log(f"Фраза {k + 1}/{len(parts)}: новая картинка")
            refs = char_refs(folder, proj, n)
            make_image(oa, build_prompt(proj, n, bool(refs)), d / f"{n['id']}.png",
                       [r for _, r in refs], log)
        make_scene_voice(t, n.get("voice") or voice, cast, d / f"{n['id']}.mp3", okey, log,
                         tune_str(n))
        new.append(n)
    proj["scenes"][idx:idx + 1] = new
    save_project(folder, proj)
    return len(new)


def srt_time(t):
    return (f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d},"
            f"{int((t % 1) * 1000):03d}")


def write_srt(text, dur, path):
    words = text.split()
    chunks = [words[i:i + 7] for i in range(0, len(words), 7)]
    t, lines = 0.0, []
    for i, ch in enumerate(chunks, 1):
        d = dur * len(ch) / max(len(words), 1)
        lines.append(f"{i}\n{srt_time(t)} --> {srt_time(t + d)}\n{' '.join(ch)}\n")
        t += d
    path.write_text("\n".join(lines), encoding="utf-8")


def estimate_parts(n, premium_voice=False, pace="calm"):
    """Примерная цена видео по статьям: (картинки, озвучка, сценарий Claude), в долларах."""
    p = IMAGE_PRICES.get((IMAGE_MODEL, IMAGE_QUALITY))
    if p is None:
        return None
    sec = {"dynamic": 4.5, "action": 2.5}.get(pace, 12.0)
    voice = n * sec / 60 * TTS_PRICE_PER_MIN if premium_voice else 0.0
    return (n + 1) * p, voice, 0.05


def estimate_usd(n, premium_voice=False, pace="calm"):
    parts = estimate_parts(n, premium_voice, pace)
    return sum(parts) if parts else 0.0


def estimate_cost(n, premium_voice=False, pace="calm"):
    if estimate_parts(n, premium_voice, pace) is None:
        return "н/д"
    return f"~${estimate_usd(n, premium_voice, pace):.2f}"


def voice_sample_wav(voice, text, okey=None, mood=""):
    """Короткий пример голоса для прослушивания: (wav, из_кэша). Повторное прослушивание бесплатно."""
    text = clean_tts_text(text)[:260]
    if not text:
        raise RuntimeError("Впишите текст для примера")
    d = OUT_ROOT / "voice_samples"
    d.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{voice}|{mood}|{text}".encode("utf-8")).hexdigest()[:16]
    wav, mp3 = d / f"{key}.wav", d / f"{key}.mp3"
    if wav.exists():
        return wav, True
    if voice.startswith("openai:"):
        if not okey:
            raise RuntimeError("Для голосов OpenAI нужен ключ OpenAI (окно «Ключи API»)")
        openai_say(okey, voice.split(":", 1)[1], text, mp3, mood)
    else:
        er, ev, ep = edge_params(mood)
        last = None
        for _ in range(2):
            try:
                edge_say(text, voice, mp3, er, ev, ep)
                last = None
                break
            except Exception as e:
                last = e
                time.sleep(0.8)
        if last:
            raise RuntimeError(f"Голос Microsoft не ответил ({type(last).__name__}). Проверьте "
                               "интернет, VPN и дату на компьютере.")
    run(["ffmpeg", "-y", "-i", mp3, "-ar", "22050", "-ac", "1", "-c:a", "pcm_s16le", wav])
    mp3.unlink(missing_ok=True)
    return wav, False


def plural(n, one, few, many):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def open_path(p):
    try:
        if os.name == "nt":
            os.startfile(p)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
    except Exception:
        pass


def error_hint(err):
    s = str(err).lower()
    if isinstance(err, FileNotFoundError) or ("ffmpeg" in s and "not found" in s):
        return "Не найден FFmpeg. Установите его и проверьте, что ffmpeg и ffprobe есть в PATH."
    if "credit" in s or "insufficient_quota" in s or "billing" in s:
        return "Пополните баланс API на странице Billing у провайдера и повторите."
    if "401" in s or "invalid x-api-key" in s or "incorrect api key" in s:
        return "Похоже, ключ API неверный. Проверьте его в окне «Ключи API» (кнопка вверху)."
    if "no audio was received" in s or "голос microsoft" in s or "403" in s and "edge" in s:
        return ("Голоса Microsoft не ответили. Чаще всего Microsoft изменил защиту, и нужен свежий "
                "edge-tts: в окне «Ключи API» нажмите «Обновить голос Microsoft» (или в Терминале: "
                "pip install -U edge-tts) и перезапустите программу. Также проверьте дату и время на компьютере, отключите VPN "
                "и «проверку HTTPS» в антивирусе, обновите программу или выберите голос OpenAI "
                "(премиум) в списке голосов. Кнопка «Проверить голос Microsoft» в окне «Ключи API» "
                "покажет точную причину.")
    if "certificate_verify_failed" in s or "local issuer certificate" in s:
        return ("Не удалось проверить сертификат сайта. Чаще всего это антивирус или фаервол, "
                "который проверяет HTTPS (в Kaspersky, ESET, Avast отключите «проверку защищённых "
                "соединений» для программы), либо неверные дата и время на компьютере. "
                "Повторите после этого.")
    if "verif" in s and "organization" in s:
        return "OpenAI просит подтвердить организацию (Settings > Organization > Verification)."
    return None


# ---------------------------------------------------------------- рендер
def ass_time(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ass_color(hex6):
    return f"&H00{hex6[4:6]}{hex6[2:4]}{hex6[0:2]}"


def write_ass(text, dur, path, W, H, opts):
    """Субтитры в формате ASS: классика или шортс (крупные слова, подсветка текущего)."""
    style = SUB_STYLES.get(opts.get("sub_style"), opts.get("sub_style") or "classic")
    accent = SUB_COLORS.get(opts.get("sub_color"), opts.get("sub_color") or "FFD400")
    font = opts.get("sub_font") or "Arial"
    if font in ("Impact",) and _has_kk(text):
        font = "Inter"          # у Impact нет казахских букв Ә Ғ Қ Ң Ө Ұ Ү Һ І
    words = [w.replace("{", "").replace("}", "") for w in text.split()]
    vertical = H > W
    if style == "shorts":
        size = int(H * (0.05 if vertical else 0.085))
        per = 2 if vertical else 3
        mv = int(H * (0.28 if vertical else 0.12))
        outline, bold = max(4, size // 14), -1
        words = [w.upper() for w in words]
    else:
        size = int(H * (0.03 if vertical else 0.043))
        per = 4 if vertical else 7
        mv = int(H * (0.2 if vertical else 0.05))
        outline, bold = max(2, size // 16), 0
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 2\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
            "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, "
            "Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
            "MarginV, Encoding\n"
            f"Style: Default,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,{bold},"
            f"0,0,0,100,100,0,0,1,{outline},2,2,{int(W * 0.06)},{int(W * 0.06)},{mv},1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
            "Effect, Text\n")
    kw = {re.sub(r"\W", "", x.lower()) for x in re.split(r"[\s,;]+", str(opts.get("hl") or ""))}
    kw.discard("")

    def is_kw(w):
        c = re.sub(r"\W", "", w.lower())
        return c in kw or (opts.get("hl_auto", True) and any(ch.isdigit() for ch in c))
    flags = [is_kw(w) for w in words]
    acc = f"{{\\c{ass_color(accent)}&}}"
    wht = "{\\c&HFFFFFF&}"
    lines, t = [], float((opts or {}).get("sub_start") or 0.0)
    total = sum(len(w) + 2 for w in words) or 1
    for i in range(0, len(words), per):
        ch = words[i:i + per]
        fl = flags[i:i + per]
        cd = dur * sum(len(w) + 2 for w in ch) / total
        if style == "shorts":
            wt = t
            for k, w in enumerate(ch):
                d = dur * (len(w) + 2) / total
                txt = " ".join(
                    (f"{{\\c{ass_color(accent)}&\\fscx112\\fscy112}}{x}"
                     f"{{\\c&HFFFFFF&\\fscx100\\fscy100}}" if j == k
                     else (acc + x + wht if fl[j] else x))
                    for j, x in enumerate(ch))
                lines.append(f"Dialogue: 0,{ass_time(wt)},{ass_time(wt + d)},Default,,0,0,0,,{txt}")
                wt += d
        else:
            lines.append(f"Dialogue: 0,{ass_time(t)},{ass_time(t + cd)},Default,,0,0,0,,"
                         + " ".join((acc + x + wht if fl[j] else x) for j, x in enumerate(ch)))
        t += cd
    path.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


def fmt_wh(opts):
    return FORMATS["9:16"] if opts and opts.get("vertical") else FORMATS["16:9"]


def look_chain(opts):
    parts = []
    f = LOOK_FILTERS.get(opts.get("look") or "", "")
    if f:
        parts.append(f)
    if opts.get("grain"):
        parts.append("noise=alls=12:allf=t+u")
    if opts.get("vignette"):
        parts.append("vignette=PI/5")
    return ("," + ",".join(parts)) if parts else ""


def sfx_file(scene, opts):
    key = scene.get("sfx") or ""
    if not key or opts.get("sfx_on") is False:
        return None
    p = HERE / "sfx" / f"{key}.mp3"
    return p if p.exists() else None


HIT_PAD = 0.7                      # тишина перед ударом, сек
TRANSITIONS = {"Жёсткая склейка": "", "Вспышка": "flash", "Зум-удар": "zoom"}


def hit_file():
    """Низкий «удар» (синтез ffmpeg), кэшируется в папке программы."""
    p = OUT_ROOT / "_cache" / "hit.wav"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        run(["ffmpeg", "-y", "-filter_complex",
             "sine=f=48:d=1.4[a];anoisesrc=d=0.5:c=brown:a=0.6[b];"
             "[a]afade=t=out:st=0.1:d=1.3[a2];[b]afade=t=out:st=0:d=0.5,lowpass=f=1200[b2];"
             "[a2][b2]amix=inputs=2:duration=longest,volume=2.4,alimiter=limit=0.95,"
             "aformat=sample_rates=44100:channel_layouts=stereo", "-t", "1.4", p])
    return p


def trans_chain(kind, W, H):
    """Переход в начале клипа: вспышка или зум-удар (первые 0.2-0.3 с)."""
    if kind == "flash":
        return ",eq=brightness='0.4*max(0,1-t/0.2)':eval=frame"
    if kind == "zoom":
        z = "(1+0.12*max(0,1-t/0.3))"
        return (f",scale=w='trunc(iw*{z}/2)*2':h='trunc(ih*{z}/2)*2':eval=frame,crop={W}:{H}")
    return ""


PUNCH_EVERY = 9.0


def punch_chain(W, H, every=PUNCH_EVERY):
    """Встряска: резкий наезд и короткая вспышка раз в ~9 секунд (первая на 4.5 с)."""
    ph = f"mod(t+{every / 2:.2f},{every:.2f})"
    z = f"(1+0.09*max(0,1-{ph}/0.5))"
    return (f",scale=w='trunc(iw*{z}/2)*2':h='trunc(ih*{z}/2)*2':eval=frame,crop={W}:{H},"
            f"eq=brightness='0.10*max(0,1-{ph}/0.18)':eval=frame")


def make_clip_base(d, scene, dur, has_audio, subs, fade, opts=None):
    opts = opts or {}
    W, H = fmt_wh(opts)
    vertical = H > W
    sid, eff = scene["id"], scene["effect"]
    frames = int(dur * 30) + 15
    crop = ("crop='min(iw,ih*9/16)':'min(ih,iw*16/9)'," if vertical
            else "crop='min(iw,ih*16/9)':'min(ih,iw*9/16)',")
    if scene.get("ai") and (d / f"{sid}.ai.mp4").exists():
        vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30")
        inp = ["-stream_loop", "-1", "-i", f"{sid}.ai.mp4"]
    elif eff == "none":
        vf = crop + f"scale={W}:{H}"
        inp = ["-loop", "1", "-framerate", "30", "-i", f"{sid}.png"]
    else:
        cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
        x, y, z = cx, cy, "min(zoom+0.0006,1.25)"
        if eff == "zoom out":
            z = "max(1.25-0.0006*on,1.0)"
        elif eff.startswith("pan"):
            z, t = "1.2", f"on/{frames}"
            x = {"pan right": f"(iw-iw/zoom)*{t}", "pan left": f"(iw-iw/zoom)*(1-{t})"}.get(eff, cx)
            y = {"pan down": f"(ih-ih/zoom)*{t}", "pan up": f"(ih-ih/zoom)*(1-{t})"}.get(eff, cy)
        elif eff in ("punch", "handheld", "dolly", "swing", "whip", "rise", "pulse"):
            t = f"min(1,on/{frames})"
            if eff == "punch":
                z = f"1+0.3*(1-pow(1-{t},3))"
            elif eff == "handheld":
                z = "1.07"
                x = "iw/2-(iw/zoom/2)+sin(on/9)*iw*0.006+sin(on/3.7)*iw*0.003"
                y = "ih/2-(ih/zoom/2)+sin(on/7+1)*ih*0.005+sin(on/4.3)*ih*0.003"
            elif eff == "dolly":
                z = f"1+0.35*{t}"
                x = f"(iw-iw/zoom)*(0.35+0.3*{t})"
            elif eff == "swing":
                z = "1.15"
                x = f"(iw-iw/zoom)/2*(1+sin(on/{frames}*6.2832))"
            elif eff == "whip":
                z = "1.22"
                x = f"(iw-iw/zoom)*(1-pow(1-min(1,on/14),3)*0.9)*(1-0.4*{t})"
            elif eff == "rise":
                z = f"1+0.2*{t}"
                y = f"(ih-ih/zoom)*(1-{t})"
            else:
                z = "1.08+0.04*sin(on/6)"
        vf = (crop + f"scale={W * 2}:{H * 2},"
              f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps=30")
        inp = ["-i", f"{sid}.png"]
    if opts.get("punch") and dur >= 6:
        vf += punch_chain(W, H)
    if opts.get("trans") in ("flash", "zoom"):
        vf += trans_chain(opts["trans"], W, H)
    pad = HIT_PAD if (scene.get("hit") and has_audio) else 0.0
    vf += look_chain(opts)
    sub_text = opts.get("sub_text", scene["narration"])
    if subs and sub_text.strip():
        write_ass(sub_text, dur - pad, d / f"{sid}.ass", W, H, dict(opts, sub_start=pad))
        vf += "," + sub_filter(f"{sid}.ass")
    if fade:
        vf += f",fade=t=in:d=0.4,fade=t=out:st={max(dur - 0.4, 0):.2f}:d=0.4"
    vf += ",format=yuv420p"
    aud = (["-i", f"{sid}.mp3"] if has_audio
           else ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"])
    enc = ["-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac",
           "-b:a", "192k", "-ar", "44100", "-ac", "2", f"{sid}.mp4"]
    sf = sfx_file(scene, opts)
    fxs = scene_fx(scene, opts)
    if sf is None and not pad and not fxs:
        run(["ffmpeg", "-y", *inp, *aud, "-vf", vf, "-af", "apad", "-t", f"{dur:.2f}", *enc],
            cwd=d)
        return
    ms = int(pad * 1000)
    ins, parts, mix = [*inp, *aud], [], ["[n]"]
    parts.append(f"[1:a]adelay={ms}:all=1,apad[n]" if pad else "[1:a]apad[n]")
    k = 2
    if sf is not None:
        vol = max(0, min(int(30 if opts.get("sfx_vol") is None else opts["sfx_vol"]), 100)) / 100
        fo = max(dur - 0.5, 0)
        ins += ["-stream_loop", "-1", "-i", sf]
        parts.append(f"[{k}:a]volume={vol:.2f},afade=t=in:d=0.5,afade=t=out:st={fo:.2f}:d=0.5[s]")
        mix.append("[s]")
        k += 1
    for fp, fv in fxs:
        fo2 = max(dur - 0.4, 0)
        ins += ["-stream_loop", "-1", "-i", fp]
        parts.append(f"[{k}:a]volume={fv:.2f},afade=t=in:d=0.25,afade=t=out:st={fo2:.2f}:d=0.4[f{k}]")
        mix.append(f"[f{k}]")
        k += 1
    if pad:
        ins += ["-i", hit_file()]
        parts.append(f"[{k}:a]adelay={ms}:all=1,volume=0.85[h]")
        mix.append("[h]")
    fc = (f"[0:v]{vf}[v];" + ";".join(parts) + ";" + "".join(mix) +
          f"amix=inputs={len(mix)}:duration=first:dropout_transition=0:normalize=0[a]")
    run(["ffmpeg", "-y", *ins, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
         "-t", f"{dur:.2f}", *enc], cwd=d)


# ---------------------------------------------------------------- звуки действий (синтез + ИИ)
FX_LABELS = {"Шаги": "walk", "Бег": "run", "Шаги зомби": "zombie_steps", "Одышка": "breath",
             "Стон зомби": "groan", "Толпа зомби": "crowd", "Вода льётся": "water"}
FX_NAMES = {v: k for k, v in FX_LABELS.items()}
FX_HELP = ("walk: person walking; run: person running fast; zombie_steps: slow heavy dragging "
           "zombie steps; breath: heavy panting / out of breath; groan: one zombie groaning; "
           "crowd: a horde of zombies groaning; water: water pouring")


def _groan(base, period, seed):
    env = f"pow(max(0,sin(PI*mod(t,{period})/{period * 0.75:.2f})),1.1)*lt(mod(t,{period}),{period * 0.75:.2f})"
    return (f"aevalsrc='(0.5*sin(2*PI*({base}+{base * 0.25:.0f}*sin(2*PI*0.8*t))*t)"
            f"+0.3*sin(2*PI*({base * 2}+{base * 0.4:.0f}*sin(2*PI*0.8*t))*t)"
            f"+0.2*(random({seed})*2-1))*{env}':s=44100:d=6,lowpass=f=1100,volume=0.7")


FX_SYNTH = {
    "walk": "aevalsrc='(random(0)*2-1)*exp(-26*mod(t,0.56))*(0.75+0.25*mod(floor(t/0.56),2))':s=44100:d=6,"
            "lowpass=f=750,highpass=f=70,volume=2.6",
    "run": "aevalsrc='(random(0)*2-1)*exp(-42*mod(t,0.27))*(0.8+0.2*mod(floor(t/0.27),2))':s=44100:d=6,"
           "lowpass=f=1200,highpass=f=80,volume=2.4",
    "zombie_steps": "aevalsrc='((random(0)*2-1)*exp(-12*mod(t,1.15))+0.3*(random(1)*2-1)*"
                    "gt(mod(t,1.15),0.4)*lt(mod(t,1.15),0.95)*sin(PI*(mod(t,1.15)-0.4)/0.55))':s=44100:d=6,"
                    "lowpass=f=420,volume=3.2",
    "breath": "aevalsrc='(random(0)*2-1)*pow(max(0,sin(2*PI*t/0.85)),2)*0.8':s=44100:d=6,"
              "highpass=f=450,lowpass=f=3200,volume=1.5",
    "groan": _groan(78, 3.0, 2),
    "water": "anoisesrc=d=6:c=white:a=0.5:r=44100,highpass=f=1800,lowpass=f=7000,"
             "tremolo=f=9:d=0.5,volume=1.5",
    "pop": "aevalsrc='0.8*sin(2*PI*(1300-5200*t)*t)*exp(-26*t)':s=44100:d=0.16",
    "tick": "aevalsrc='0.7*sin(2*PI*2400*t)*exp(-130*t)':s=44100:d=0.06",
    "whoosh": "aevalsrc='(random(0)*2-1)*pow(sin(PI*t/0.45),2)':s=44100:d=0.45,highpass=f=500,"
              "lowpass=f=5000,volume=0.9",
    "chime": "aevalsrc='0.5*(sin(2*PI*880*t)+0.7*sin(2*PI*1320*t))*exp(-6*t)':s=44100:d=0.7",
}


def fx_cache_dir():
    d = OUT_ROOT / "_cache" / "fx"
    d.mkdir(parents=True, exist_ok=True)
    return d


def fx_wav(key):
    """Готовый звук из встроенных (синтез ffmpeg, бесплатно); создаётся один раз."""
    if key not in FX_SYNTH and key != "crowd":
        return None
    out = fx_cache_dir() / f"{key}.wav"
    if out.exists():
        return out
    tail = ["-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", out]
    if key == "crowd":
        ins = []
        for b, per, sd in ((70, 2.7, 3), (92, 3.1, 4), (118, 3.6, 5)):
            ins += ["-f", "lavfi", "-i", _groan(b, per, sd)]
        run(["ffmpeg", "-y", *ins, "-filter_complex",
             "amix=inputs=3:duration=longest:normalize=0,volume=0.5", "-t", "6", *tail])
    else:
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", FX_SYNTH[key], "-t", "6" if key not in (
            "pop", "tick", "whoosh", "chime") else "1", *tail])
    return out


def fx_ai(prompt, log=None):
    """Звук по описанию через fal.ai (платно); None, если нет ключа или сервис не ответил."""
    key = CUR.get("fkey")
    if not key:
        return None
    out = fx_cache_dir() / f"ai_{hashlib.md5(prompt.encode('utf-8')).hexdigest()[:12]}.mp3"
    if out.exists():
        return out
    try:
        fal_audio(key, f"Sound effect, no music, no voice, clean recording: {prompt}", 6, out,
                  300, min_secs=5, price=0.05)
        return out
    except Exception as e:
        if log:
            log(f"Звук ИИ не получился ({str(e)[:80]})")
        return None


def scene_fx(scene, opts):
    """[(файл, громкость)] для звуков действий сцены."""
    if (opts or {}).get("sfx_on") is False:
        return []
    out = []
    for it in (scene.get("fx") or [])[:3]:
        try:
            k, vol = it.get("k"), float(it.get("vol", 0.6))
            f = fx_ai(it.get("prompt", "")) if k == "ai" and it.get("prompt") else fx_wav(k)
        except Exception:
            continue
        if f:
            out.append((f, max(0.05, min(vol, 1.0))))
    return out


def fx_to_text(fx):
    return ", ".join(FX_NAMES.get(i.get("k"), i.get("prompt", "")) for i in fx or [])


def text_to_fx(txt):
    out = []
    for tok in re.split(r"[,;\n]+", str(txt)):
        tok = tok.strip()
        if not tok:
            continue
        k = FX_LABELS.get(next((n for n in FX_LABELS if n.lower() == tok.lower()), ""))
        out.append({"k": k, "vol": 0.6} if k else {"k": "ai", "prompt": tok[:120], "vol": 0.6})
    return out[:3]


def info_events(info, pad):
    """Звуки инфографики: [(время, звук, громкость)]."""
    ev = []
    if info.get("timer"):
        ev.append((pad + 0.0, "whoosh", 0.5))
    ct = info.get("counter")
    if ct:
        ev.append((pad + 0.1, "whoosh", 0.5))
        ev += [(pad + 0.45 + j * 0.07, "tick", 0.35) for j in range(21)]
        try:
            if float(ct.get("to", 0)) > float(ct.get("from", 0)):
                ev.append((pad + 2.0, "chime", 0.5))
        except (TypeError, ValueError):
            pass
    for i in range(len(info.get("labels") or [])):
        ev.append((pad + 0.35 + i * 0.5, "pop", 0.85))
    return ev


def info_sound_track(info, pad, dur, path):
    """Дорожка со звуками появления инфографики (смешивается питоном, без numpy)."""
    import wave
    import array
    sr = 44100
    n = int((dur + 0.5) * sr)
    buf = array.array("i", [0]) * n
    cache = {}
    for t, name, vol in info_events(info, pad):
        if name not in cache:
            with wave.open(str(fx_wav(name)), "rb") as w:
                cache[name] = array.array("h", w.readframes(w.getnframes()))
        smp, st = cache[name], int(t * sr)
        for j in range(min(len(smp), n - st)):
            if st + j >= 0:
                buf[st + j] += int(smp[j] * vol)
    out = array.array("h", [max(-32000, min(32000, v)) for v in buf])
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(out.tobytes())


# ---------------------------------------------------------------- инфографика поверх кадра
def ui_font(size):
    for name in ("arialbd.ttf", "Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                 "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "impact.ttf"):
        try:
            return ImageFont.truetype(name, int(size))
        except Exception:
            continue
    return ImageFont.load_default(int(size))


def labels_to_text(labels):
    return "\n".join(f"{l['text']} | {round(l['x'] * 100)} {round(l['y'] * 100)}" for l in labels or [])


def text_to_labels(txt):
    """Строки «ВОДА | 30 40» (подпись и точка в процентах) -> список подписей."""
    out = []
    lines = [x.strip() for x in str(txt).splitlines() if x.strip()]
    for i, line in enumerate(lines[:6]):
        name, _, pos = line.partition("|")
        nums = re.findall(r"\d+(?:[.,]\d+)?", pos)
        if len(nums) >= 2:
            x, y = (float(n.replace(",", ".")) / 100 for n in nums[:2])
        else:
            x, y = 0.25 + 0.5 * (i % 2), 0.28 + 0.1 * i
        out.append({"text": name.strip()[:24], "x": max(0.02, min(x, 0.98)),
                    "y": max(0.02, min(y, 0.98))})
    return [o for o in out if o["text"]]


def info_active(scene):
    i = scene.get("info") or {}
    return bool(i.get("labels") or i.get("timer") or i.get("counter"))


def parse_clock(txt):
    try:
        parts = [int(x) for x in str(txt).strip().split(":")]
    except ValueError:
        return None
    sec = 0
    for x in parts:
        sec = sec * 60 + x
    return sec


def fmt_clock(sec):
    sec = max(0, int(round(sec)))
    return f"{sec // 60}:{sec % 60:02d}" if sec < 3600 else f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def _back(t):
    t = max(0.0, min(t, 1.0))
    c1 = 1.70158
    return 1 + (c1 + 1) * (t - 1) ** 3 + c1 * (t - 1) ** 2


def _ease(t):
    t = max(0.0, min(t, 1.0))
    return 1 - (1 - t) ** 3


def _pill(text, font, pad, fill, fg, outline=None, border=0):
    tmp = Image.new("RGBA", (4, 4))
    bb = ImageDraw.Draw(tmp).textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    w, h = tw + pad * 2, th + int(pad * 1.2)
    im = Image.new("RGBA", (w + 6, h + 6), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((3, 3, 3 + w, 3 + h), radius=h // 2, fill=fill,
                        outline=outline, width=border)
    d.text((3 + pad - bb[0], 3 + (h - th) // 2 - bb[1]), text, font=font, fill=fg)
    return im


def draw_info_frame(info, t, pad, dur, W, H):
    """Один кадр слоя: подписи с указкой, таймер, счётчик. t считается от начала клипа."""
    u = min(W, H) / 1080.0
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    body = max(dur - pad, 0.5)
    tm = info.get("timer")
    if tm:
        a, b = parse_clock(tm.get("from")), parse_clock(tm.get("to"))
        if a is not None and b is not None:
            k = max(0.0, min((t - pad) / body, 1.0))
            f = ui_font(40 * u)
            pill = _pill(fmt_clock(a + (b - a) * k) + ("  " + tm["label"] if tm.get("label") else ""),
                         f, int(26 * u), (22, 22, 26, 225), (255, 255, 255, 255))
            sc = _back((t - pad) / 0.35)
            if sc > 0.02:
                p2 = pill.resize((max(1, int(pill.width * sc)), max(1, int(pill.height * sc))))
                im.alpha_composite(p2, (int(0.05 * W), int(0.06 * H)))
    ct = info.get("counter")
    if ct:
        try:
            v0, v1 = float(ct.get("from", 0)), float(ct.get("to", 0))
        except (TypeError, ValueError):
            v0 = v1 = 0.0
        k = _ease((t - pad - 0.4) / 1.5)
        val = int(round(v0 + (v1 - v0) * k))
        cw, ch = int(0.62 * min(W, H) * 0.95 / 0.95), int(150 * u)
        cw = int(min(W * 0.7, 650 * u))
        card = Image.new("RGBA", (cw + 8, ch + 8), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle((4, 4, 4 + cw, 4 + ch), radius=int(26 * u), fill=(250, 250, 246, 245),
                             outline=(60, 60, 66, 255), width=max(2, int(3 * u)))
        # капля
        cx, cy, r = int(4 + 62 * u), int(4 + ch * 0.58), int(30 * u)
        cd.ellipse((cx - r, cy - r // 3, cx + r, cy + r + r // 3), fill=(46, 134, 222, 255))
        cd.polygon([(cx, cy - int(r * 1.5)), (cx - int(r * 0.85), cy + int(r * 0.1)),
                    (cx + int(r * 0.85), cy + int(r * 0.1))], fill=(46, 134, 222, 255))
        cd.text((int(4 + 120 * u), int(4 + 20 * u)), str(ct.get("label", "")).upper()[:22],
                font=ui_font(26 * u), fill=(90, 90, 96, 255))
        cd.text((int(4 + 120 * u), int(4 + 52 * u)), f"{val} {str(ct.get('unit', '')).upper()}".strip(),
                font=ui_font(64 * u), fill=(20, 20, 24, 255))
        delta = v1 - v0
        if v0 > 0 and delta > 0 and k >= 1:
            chip = _pill(f"+{int(delta)}", ui_font(28 * u), int(14 * u), (60, 190, 120, 255),
                         (255, 255, 255, 255))
            card.alpha_composite(chip, (cw - chip.width - 4, 0))
        sc = _back((t - pad - 0.1) / 0.4)
        if sc > 0.02:
            c2 = card.resize((max(1, int(card.width * sc)), max(1, int(card.height * sc))))
            im.alpha_composite(c2, (int((W - c2.width) / 2), int(0.14 * H)))
    f = ui_font(46 * u)
    taken = []
    for i, lab in enumerate(info.get("labels") or []):
        t0 = pad + 0.35 + i * 0.5
        a = (t - t0) / 0.3
        if a <= 0:
            continue
        sc = _back(a)
        px_, py_ = float(lab.get("x", 0.5)) * W, float(lab.get("y", 0.5)) * H
        pill = _pill(str(lab.get("text", "")).upper()[:24], f, int(22 * u), (252, 252, 250, 255),
                     (22, 22, 26, 255), (50, 50, 56, 255), max(2, int(3 * u)))
        right = px_ < W * 0.5
        dy = -0.075 * H if i % 2 == 0 else 0.075 * H
        ex = px_ + 0.06 * W if right else px_ - 0.06 * W - pill.width
        ex = max(0.03 * W, min(ex, 0.97 * W - pill.width))
        ey = max(0.03 * H, min(py_ + dy - pill.height / 2, 0.95 * H - pill.height))
        band = (0.6 * H, 0.8 * H) if H > W else (0.78 * H, 1.0 * H)     # здесь стоят субтитры
        for _ in range(12):                                            # не налезать друг на друга и на субтитры
            hit_ = any(ex < r_[2] and ex + pill.width > r_[0] and ey < r_[3] and
                       ey + pill.height > r_[1] for r_ in taken)
            hit_ = hit_ or (ey + pill.height > band[0] and ey < band[1])
            if not hit_:
                break
            ey = ey + pill.height * 1.25 if ey + pill.height * 2.5 < band[0] or ey >= band[1] \
                else (band[0] - pill.height * 1.1 if py_ < band[0] else band[1] + 0.01 * H)
            ey = max(0.03 * H, min(ey, 0.95 * H - pill.height))
        taken.append((ex, ey, ex + pill.width, ey + pill.height))
        ax = ex if right else ex + pill.width
        ay = ey + pill.height / 2
        lx, ly = px_ + (ax - px_) * min(sc, 1.0), py_ + (ay - py_) * min(sc, 1.0)
        d.line([(px_, py_), (lx, ly)], fill=(250, 250, 246, 255), width=max(3, int(5 * u)))
        ph = ((t - t0) % 1.3) / 1.3                                   # пульсирующее кольцо у точки
        rr = int((14 + 34 * ph) * u)
        d.ellipse((px_ - rr, py_ - rr, px_ + rr, py_ + rr), outline=(250, 250, 246, int(200 * (1 - ph))),
                  width=max(2, int(3 * u)))
        r = int(11 * u)
        d.ellipse((px_ - r, py_ - r, px_ + r, py_ + r), fill=(250, 250, 246, 255),
                  outline=(50, 50, 56, 255), width=max(2, int(3 * u)))
        p2 = pill.resize((max(1, int(pill.width * sc)), max(1, int(pill.height * sc))))
        cxp, cyp = ex + pill.width / 2, ey + pill.height / 2 + 5 * u * math.sin(2 * math.pi * (t - t0) * 0.7)
        im.alpha_composite(p2, (int(cxp - p2.width / 2), int(cyp - p2.height / 2)))
    return im


def render_info_overlay(path, info, dur, pad, W, H, fps=30):
    """Прозрачное видео со слоем инфографики (кадры рисуются в PIL и идут в ffmpeg)."""
    n = int(dur * fps) + 2
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(fps),
           "-i", "-", "-c:v", "qtrle", str(path)]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE)
    last_key, last_raw = None, b""
    try:
        for k in range(n):
            t = k / fps
            key = k if t - pad < 3.4 else int(t - pad)    # дальше меняется только таймер
            if key != last_key or not last_raw:
                last_raw = draw_info_frame(info, t, pad, dur, W, H).tobytes()
                last_key = key
            pr.stdin.write(last_raw)
        pr.stdin.close()
    except BrokenPipeError:
        pass
    err = pr.stderr.read().decode("utf-8", "ignore")
    if pr.wait() != 0:
        raise RuntimeError("слой инфографики не собрался:\n" + err[-800:])


def add_info_layer(d, scene, dur, pad, W, H):
    """Накладывает слой инфографики на готовый клип сцены."""
    d = Path(d)
    sid = scene["id"]
    ov, src, out = d / f"{sid}.ov.mov", d / f"{sid}.mp4", d / f"{sid}.ovr.mp4"
    render_info_overlay(ov, scene["info"], dur, pad, W, H)
    snd = d / f"{sid}.ovs.wav"
    with_sound = bool(info_events(scene["info"], pad)) and scene.get("info_sound", True)
    if with_sound:
        info_sound_track(scene["info"], pad, dur, snd)
        run(["ffmpeg", "-y", "-i", src, "-i", ov, "-i", snd, "-filter_complex",
             "[0:v][1:v]overlay=0:0:format=auto[v];[0:a][2:a]amix=inputs=2:duration=first:"
             "dropout_transition=0:normalize=0[a]", "-map", "[v]", "-map", "[a]", "-c:v", "libx264",
             "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-r", "30",
             "-t", f"{dur:.2f}", out])
    else:
        run(["ffmpeg", "-y", "-i", src, "-i", ov, "-filter_complex",
             "[0:v][1:v]overlay=0:0:format=auto[v]", "-map", "[v]", "-map", "0:a", "-c:v", "libx264",
             "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "copy", "-r", "30",
             "-t", f"{dur:.2f}", out])
    os.replace(out, src)
    ov.unlink(missing_ok=True)
    snd.unlink(missing_ok=True)


def make_clip(d, scene, dur, has_audio, subs, fade, opts=None):
    make_clip_base(d, scene, dur, has_audio, subs, fade, opts)
    if info_active(scene):
        W, H = fmt_wh(opts or {})
        add_info_layer(d, scene, dur, HIT_PAD if (scene.get("hit") and has_audio) else 0.0, W, H)


def audit_cast(akey, data, log=None):
    """Второй проход: в каждой сцене перечислены ВСЕ, кто виден в кадре (зомби, враги, второстепенные)."""
    try:
        rows = [{"i": i, "narration": sc.get("narration", "")[:260],
                 "image": sc.get("image_prompt", "")[:300], "cast": sc.get("cast", [])}
                for i, sc in enumerate(data.get("scenes", []))]
        txt = claude_text(
            akey, "You are a continuity supervisor for an animated video. Return ONLY JSON.",
            f"Characters now: {json.dumps(data.get('characters', []), ensure_ascii=False)}\n"
            f"Scenes: {json.dumps(rows, ensure_ascii=False)}\n\n"
            "Find every character, creature or group that appears in the narration or the image "
            "prompt of any scene (zombies, a horde, enemies, a dog, neighbors...). Return the FULL "
            "character list (max 6, keep existing ones unchanged, add missing recurring ones with a "
            "fixed English visual description and gender male/female/'' ) and for every scene the "
            "complete cast of names visible in that frame. If a visible character is missing from a "
            'scene\'s image prompt, rewrite that image prompt (English) to show them.\nJSON: '
            '{"characters": [{"name": str, "description": str, "gender": str}], '
            '"scenes": [{"i": int, "cast": [str], "image_prompt": str}]}', 6000, "continuity")
        j = parse_json_text(txt)
        chars = [c for c in j.get("characters", []) if isinstance(c, dict) and c.get("name")
                 and c.get("description")][:6]
        if chars and len(chars) >= len(data.get("characters") or []):
            data["characters"] = chars
        names = {c["name"] for c in data.get("characters", []) if isinstance(c, dict)}
        changed = 0
        for r in j.get("scenes", []):
            try:
                sc = data["scenes"][int(r["i"])]
            except (KeyError, ValueError, IndexError, TypeError):
                continue
            cast = [n for n in (r.get("cast") or []) if n in names]
            if cast != sc.get("cast"):
                changed += 1
            sc["cast"] = cast
            if r.get("image_prompt"):
                sc["image_prompt"] = str(r["image_prompt"])
        if log:
            log(f"Проверка героев: в списке {len(names)}, поправлено сцен: {changed}")
    except Exception as e:
        if log:
            log(f"Проверка героев пропущена ({str(e)[:80]})")
    return data


def locate_labels(akey, folder, scene, texts):
    """Находит на картинке места для готовых подписей (vision)."""
    png = Path(folder) / "scenes" / f"{scene['id']}.png"
    im = Image.open(png).convert("RGB")
    im.thumbnail((768, 768))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    txt = claude_vision(
        akey, "You place pop-up labels on a picture. Return ONLY JSON.",
        f"Labels: {json.dumps(texts, ensure_ascii=False)}. For each label give x and y (0..1, "
        "fractions of the image width and height) of the visible object it names; if the object is "
        'not visible, use a sensible empty spot.\nJSON: {"points": [{"x": float, "y": float}]}',
        [buf.getvalue()], 400, "инфографика")
    pts = parse_json_text(txt).get("points") or []
    out = []
    for i, tx in enumerate(texts):
        try:
            x, y = float(pts[i]["x"]), float(pts[i]["y"])
        except (IndexError, KeyError, TypeError, ValueError):
            x, y = 0.25 + 0.5 * (i % 2), 0.3 + 0.1 * i
        out.append({"text": tx, "x": max(0.05, min(x, 0.95)), "y": max(0.1, min(y, 0.9))})
    return out


def ai_director(akey, proj, folder, do_info=True, do_sounds=True, ai_sounds=False, log=None,
                max_vision=12):
    """ИИ расставляет по всему ролику звуки действий и инфографику (подписи, таймеры, счётчики)."""
    log = log or (lambda m: None)
    scenes, cast = proj["scenes"], migrate_cast(proj)
    names = {c["id"]: c["name"] for c in cast}
    lang = proj.get("lang_code", "en")
    n_info = n_fx = vis = 0
    for a in range(0, len(scenes), 20):
        chunk = scenes[a:a + 20]
        rows = [{"i": a + k, "narration": plain_text(sc["narration"], cast)[:240],
                 "image": sc.get("image_prompt", "")[:260],
                 "cast": [names.get(i, i) for i in sc.get("cast", [])]}
                for k, sc in enumerate(chunk)]
        want = []
        if do_sounds:
            want.append(
                "sounds: for each scene 0-2 sound effects that match what physically happens in "
                "the frame, ONLY when clearly relevant (a person running -> run; out of breath -> "
                "breath; a zombie walking -> zombie_steps; zombies near -> groan or crowd; pouring "
                "water -> water; a person walking -> walk). Presets: " + FX_HELP + ". "
                + ("If nothing fits you may use {\"k\":\"ai\",\"prompt\":\"short English sound "
                   "description\"} at most 4 times in total. " if ai_sounds else "Use presets only. ")
                + 'Each sound: {"k": preset, "vol": 0.3-0.8}.')
        if do_info:
            want.append(
                "info: ONLY for about one scene in four, where it helps the viewer (resources, "
                "dangers, countdowns, numbers). labels: 1-3 objects, text 1-2 words UPPERCASE in "
                f"the language of the narration ({lang}). timer: {{\"from\":\"28:42\",\"to\":\"26:12\","
                "\"label\":\"\"}} only for a countdown storyline, continuing from the previous "
                "timer. counter: {\"label\":\"WATER\",\"from\":0,\"to\":73,\"unit\":\"GAL\"} for a "
                "resource quantity, continuing from the previous counter value. hl: 1-2 words copied "
                "exactly from the narration to highlight.")
        try:
            txt = claude_text(
                akey, "You are the sound designer and infographic director of a viral survival "
                      "video. Return ONLY JSON.",
                f"Scenes: {json.dumps(rows, ensure_ascii=False)}\n\n" + "\n".join(want) +
                '\nJSON: {"scenes": [{"i": int, "sounds": [..], "info": {"labels": [str], '
                '"timer": obj|null, "counter": obj|null}|null, "hl": [str]}]}', 5000, "режиссёр")
            res = parse_json_text(txt).get("scenes", [])
        except Exception as e:
            log(f"Режиссёр: пачка {a // 20 + 1} пропущена ({str(e)[:80]})")
            continue
        for r in res:
            try:
                sc = scenes[int(r["i"])]
            except (KeyError, ValueError, IndexError, TypeError):
                continue
            if do_sounds:
                fx = []
                for it in (r.get("sounds") or [])[:2]:
                    if not isinstance(it, dict):
                        continue
                    k = it.get("k")
                    try:
                        vol = max(0.2, min(float(it.get("vol", 0.55)), 0.9))
                    except (TypeError, ValueError):
                        vol = 0.55
                    if k in FX_NAMES:
                        fx.append({"k": k, "vol": vol})
                    elif k == "ai" and ai_sounds and it.get("prompt"):
                        fx.append({"k": "ai", "prompt": str(it["prompt"])[:120], "vol": vol})
                sc["fx"] = fx
                n_fx += bool(fx)
            if do_info:
                inf = r.get("info") if isinstance(r.get("info"), dict) else None
                new = {}
                if inf:
                    texts = [str(x if not isinstance(x, dict) else x.get("text", ""))[:24]
                             for x in (inf.get("labels") or [])][:3]
                    texts = [t for t in texts if t.strip()]
                    if texts:
                        try:
                            if vis < max_vision:
                                vis += 1
                                new["labels"] = locate_labels(akey, folder, sc, texts)
                            else:
                                raise RuntimeError
                        except Exception:
                            new["labels"] = text_to_labels("\n".join(texts))
                    tm = inf.get("timer")
                    if isinstance(tm, dict) and parse_clock(tm.get("from")) is not None \
                            and parse_clock(tm.get("to")) is not None:
                        new["timer"] = {"from": str(tm["from"]), "to": str(tm["to"]),
                                        "label": str(tm.get("label", ""))[:10]}
                    ct = inf.get("counter")
                    if isinstance(ct, dict):
                        try:
                            new["counter"] = {"label": str(ct.get("label", ""))[:22],
                                              "from": float(ct["from"]), "to": float(ct["to"]),
                                              "unit": str(ct.get("unit", ""))[:6]}
                            for kk in ("from", "to"):
                                if new["counter"][kk] == int(new["counter"][kk]):
                                    new["counter"][kk] = int(new["counter"][kk])
                        except (KeyError, TypeError, ValueError):
                            pass
                if new:
                    sc["info"] = new
                    n_info += 1
                else:
                    sc.pop("info", None)
                hl = r.get("hl") or []
                sc["hl"] = ", ".join(str(x) for x in hl[:3]) if isinstance(hl, list) else str(hl)
            sc["clip_key"] = ""
        log(f"Режиссёр: обработано сцен {min(a + 20, len(scenes))}/{len(scenes)}")
    save_project(folder, proj)
    return n_info, n_fx


def auto_info(akey, folder, scene, lang_hint=""):
    """Claude смотрит на картинку и предлагает подписи с точками и ключевые слова."""
    png = Path(folder) / "scenes" / f"{scene['id']}.png"
    im = Image.open(png).convert("RGB")
    im.thumbnail((768, 768))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    txt = claude_vision(
        akey, "You design survival-guide infographics for short videos. Return ONLY JSON.",
        f"Narration of this frame: {scene['narration']}\nLook at the picture. Choose 1-4 important "
        "visible objects worth a pop-up label. For each give: text (1-2 words, UPPERCASE, in the "
        "same language as the narration), x and y (0..1, fractions of image width/height where the "
        "object is). Also give hl: 1-2 words copied exactly from the narration that deserve "
        'highlighting.\nJSON: {"labels": [{"text": str, "x": float, "y": float}], "hl": [str]}',
        [buf.getvalue()], 600, "инфографика")
    j = parse_json_text(txt)
    labs = []
    for l in (j.get("labels") or [])[:4]:
        try:
            labs.append({"text": str(l["text"])[:24], "x": max(0.05, min(float(l["x"]), 0.95)),
                         "y": max(0.1, min(float(l["y"]), 0.9))})
        except (KeyError, TypeError, ValueError):
            continue
    return labs, ", ".join(str(x) for x in (j.get("hl") or [])[:3])


def fmt_ts(t):
    t = int(t)
    return (f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600
            else f"{t // 60}:{t % 60:02d}")


def scene_dur(s):
    return float(s.get("dur_calc") or s.get("duration") or 8.0)


def make_chapters(proj, min_len=10):
    out, t, last = [], 0.0, None
    for i, s in enumerate(proj["scenes"]):
        if last is None or t - last >= min_len:
            title = (s.get("chapter") or " ".join(plain_text(s["narration"], migrate_cast(proj))
                                                  .split()[:5]) or f"{i + 1}").strip()
            out.append((fmt_ts(t), title[:1].upper() + title[1:]))
            last = t
        t += scene_dur(s)
    return out


def youtube_description(proj):
    code = proj.get("lang_code", "en")
    ch = make_chapters(proj)
    txt = (proj.get("description") or "").strip()
    if len(ch) >= 3:
        txt += f"\n\n{CHAPTERS_WORD.get(code, 'Chapters')}:\n" + "\n".join(f"{t} {n}" for t, n in ch)
    return txt


def write_full_srt(proj, path):
    t, n, lines = 0.0, 1, []
    for s in proj["scenes"]:
        d = scene_dur(s)
        words = plain_text(s["narration"], migrate_cast(proj)).split()
        chunks = [words[i:i + 7] for i in range(0, len(words), 7)]
        tt = t
        for ch in chunks:
            dd = d * len(ch) / max(len(words), 1)
            lines.append(f"{n}\n{srt_time(tt)} --> {srt_time(tt + dd)}\n{' '.join(ch)}\n")
            tt += dd
            n += 1
        t += d
    path.write_text("\n".join(lines), encoding="utf-8")


def render(folder, proj, voice, st, log, okey=None):
    d = folder / "scenes"
    scenes = proj["scenes"]
    if not scenes:
        raise RuntimeError("Нет сцен для сборки")
    CUR["folder"] = folder
    clips, dips, tcur = [], [], 0.0
    opts = {k: st.get(k) for k in ("vertical", "sub_style", "sub_color", "sub_font", "look",
                                   "grain", "vignette", "sfx_on", "sfx_vol", "punch", "trans")}
    for i, s in enumerate(scenes, 1):
        img, aud, clip = d / f"{s['id']}.png", d / f"{s['id']}.mp3", d / f"{s['id']}.mp4"
        if not img.exists():
            raise RuntimeError(f"У сцены {i} нет картинки. Нарисуйте её заново "
                               "или подставьте свой файл.")
        narr = s["narration"].strip()
        cast = migrate_cast(proj)
        sub_text = plain_text(narr, cast)
        if narr and (s.get("audio_dirty") or not aud.exists()):
            log(f"Сцена {i}: записываю голос")
            make_scene_voice(narr, s.get("voice") or voice, cast, aud, okey, log, tune_str(s))
            s["audio_dirty"] = False
        if not narr and aud.exists():
            aud.unlink()
        has_audio = aud.exists()
        manual = float(s.get("duration") or 0)
        dur = manual if manual > 0 else (audio_duration(aud) + 0.4 if has_audio else 3.0)
        hit = bool(s.get("hit")) and has_audio
        if hit:
            dur += HIT_PAD
            dips.append((tcur, tcur + HIT_PAD))
        tcur += dur
        s["dur_calc"] = round(dur, 2)
        ai = ai_path(folder, s)
        use_ai = bool(s.get("ai")) and ai.exists()
        subkey = [st.get("sub_style"), st.get("sub_color"), st.get("sub_font")] if st["subs"] else 0
        key = "|".join(map(str, [
            ai.stat().st_mtime_ns if use_ai else 0,
            img.stat().st_mtime_ns, aud.stat().st_mtime_ns if has_audio else 0,
            s["effect"], dur, sub_text if st["subs"] else "", st["subs"], st["fade"],
            bool(st.get("vertical")), subkey, st.get("look"), st.get("grain"),
            st.get("vignette"), (s.get("sfx"), st.get("sfx_vol")) if sfx_file(s, opts) else 0,
            bool(st.get("punch")) and dur >= 6, hit, st.get("trans") if i > 1 else "",
            json.dumps(s.get("info") or {}, sort_keys=True), s.get("hl", ""),
            json.dumps(s.get("fx") or [], sort_keys=True)]))
        if clip.exists() and s.get("clip_key") == key:
            log(f"Сцена {i}/{len(scenes)}: без изменений, беру готовый клип")
        else:
            log(f"Сцена {i}/{len(scenes)}: собираю клип")
            make_clip(d, s, dur, has_audio, st["subs"], st["fade"],
                      dict(opts, sub_text=sub_text, trans=st.get("trans") if i > 1 else "",
                           hl=s.get("hl", "")))
            s["clip_key"] = key
        clips.append(clip)
    proj["settings"] = dict(st)
    save_project(folder, proj)

    log("Склеиваю сцены...")
    lst = folder / "list.txt"
    lst.write_text("\n".join("file '" + c.as_posix().replace("'", "'\\''") + "'"
                             for c in clips), encoding="utf-8")
    suffix = "_shorts" if st.get("vertical") else ""
    joined, final = folder / f"joined{suffix}.mp4", folder / f"final{suffix}.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined])
    music = st.get("music")
    if music and Path(music).exists():
        log("Накладываю музыку...")
        add_music(joined, final, music, st["vol"], st.get("duck", True), dips)
        joined.unlink()
    else:
        os.replace(joined, final)
    write_meta(folder, proj)
    write_full_srt(proj, folder / "subtitles.srt")
    log(f"ГОТОВО: {final}")
    return final


def add_music(joined, final, music, vol_pct, duck=True, dips=()):
    """Музыка под видео: громкость, приглушение под голос, провалы в паузах перед ударом."""
    vol = vol_pct / 100
    mchain = f"[1:a]volume={vol * (1.6 if duck else 1):.2f}"
    for x, y in dips:
        mchain += f",volume=0.08:enable='between(t,{x:.2f},{y:.2f})'"
    if duck:
        fc = (mchain + "[m];[0:a]asplit=2[v][sc];[m][sc]sidechaincompress=threshold=0.03:"
              "ratio=9:attack=15:release=450:makeup=1[md];"
              "[v][md]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]")
    else:
        fc = (mchain + "[m];[0:a][m]amix=inputs=2:duration=first:dropout_transition=0:"
              "normalize=0[a]")
    run(["ffmpeg", "-y", "-i", joined, "-stream_loop", "-1", "-i", music,
         "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
         "-shortest", final])


# ---------------------------------------------------------------- Shorts
SHORT_MIN, SHORT_MAX = 28.0, 55.0


def scene_len(folder, s):
    """Длина сцены в ролике (по озвучке, если сцена ещё не собиралась)."""
    aud = Path(folder) / "scenes" / f"{s['id']}.mp3"
    manual = float(s.get("duration") or 0)
    if manual > 0:
        d = manual
    elif aud.exists() and s["narration"].strip():
        d = audio_duration(aud) + 0.4
    else:
        d = float(s.get("dur_calc") or 3.0)
    if s.get("hit") and s["narration"].strip():
        d += HIT_PAD
    return d


def fit_short_range(lens, a, b, lo=SHORT_MIN, hi=SHORT_MAX):
    """Подгоняет диапазон сцен a..b под 28-55 секунд."""
    n = len(lens)
    a, b = max(0, min(a, n - 1)), max(0, min(b, n - 1))
    if b < a:
        a, b = b, a
    tot = lambda x, y: sum(lens[x:y + 1])
    while tot(a, b) > hi and b > a:
        b -= 1
    while tot(a, b) < lo:
        if b < n - 1 and tot(a, b + 1) <= hi + 8:
            b += 1
        elif a > 0 and tot(a - 1, b) <= hi + 8:
            a -= 1
        else:
            break
    return a, b


def pick_shorts(api_key, proj, folder, n=4, target=40, lang_name="English"):
    """Claude выбирает n самых цепляющих фрагментов; результат: [{start,end,sec,title,hook,why}]."""
    scenes, cast = proj["scenes"], migrate_cast(proj)
    lens = [scene_len(folder, sc) for sc in scenes]
    rows = [{"i": i, "sec": round(lens[i], 1), "text": plain_text(sc["narration"], cast)[:200],
             "key": bool(sc.get("key")), "hit": bool(sc.get("hit"))}
            for i, sc in enumerate(scenes)]
    found = []
    try:
        txt = claude_text(
            api_key, "You are a YouTube Shorts editor. Return ONLY JSON. Titles and hooks are "
                     f"written in {lang_name}.",
            f"Video: {proj.get('title', '')}\nScenes (index, seconds, text):\n"
            f"{json.dumps(rows, ensure_ascii=False)}\n\nPick {n} DIFFERENT, non-overlapping "
            f"segments of consecutive scenes, each about {target} seconds long in total "
            f"({SHORT_MIN:.0f}-{SHORT_MAX:.0f} s). Each must work on its own, start with the "
            "most gripping moment (not a slow intro) and end on a punch or a cliffhanger. For "
            "each give a Shorts title (max 70 chars), a hook line shown on screen in the first "
            "2 seconds (max 7 words, curiosity or shock, never clickbait lies) and a short "
            "reason.\nJSON: {\"shorts\": [{\"start\": int, \"end\": int, \"title\": str, "
            "\"hook\": str, \"why\": str}]}", 3000, "shorts")
        found = parse_json_text(txt).get("shorts", [])
    except Exception:
        found = []
    out, used = [], set()
    for f in found:
        try:
            a, b = fit_short_range(lens, int(f["start"]), int(f["end"]))
        except (KeyError, TypeError, ValueError):
            continue
        if used & set(range(a, b + 1)):
            continue
        used |= set(range(a, b + 1))
        out.append({"start": a, "end": b, "sec": round(sum(lens[a:b + 1]), 1),
                    "title": str(f.get("title", ""))[:100], "hook": str(f.get("hook", ""))[:60],
                    "why": str(f.get("why", ""))[:160]})
    if not out:                                   # запасной вариант: ключевые и «удар»-сцены
        starts = [i for i, sc in enumerate(scenes) if sc.get("key") or sc.get("hit")] or \
            list(range(0, len(scenes), max(len(scenes) // max(n, 1), 1)))
        for a0 in starts:
            a, b = fit_short_range(lens, a0, a0 + 3)
            if used & set(range(a, b + 1)):
                continue
            used |= set(range(a, b + 1))
            first = plain_text(scenes[a]["narration"], cast).split()
            out.append({"start": a, "end": b, "sec": round(sum(lens[a:b + 1]), 1),
                        "title": (scenes[a].get("chapter") or proj.get("title") or "")[:70],
                        "hook": " ".join(first[:6]), "why": "ключевой момент"})
            if len(out) >= n:
                break
    out.sort(key=lambda x: x["start"])
    return out[:n]


def write_hook_ass(text, path, W=1080, H=1920, until=2.8):
    size = int(H * 0.055)
    t = " ".join(text.upper().split())[:60].replace("{", "").replace("}", "")
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
            "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, "
            "Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
            "MarginV, Encoding\n"
            f"Style: Hook,{'Inter' if _has_kk(text) else 'Impact'},{size},&H0000D7FF,&H0000D7FF,&H00000000,&H80000000,-1,0,0,0,"
            f"100,100,0,0,1,{max(6, size // 10)},3,8,{int(W * 0.07)},{int(W * 0.07)},{int(H * 0.14)},1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
            "Effect, Text\n")
    ev = (f"Dialogue: 0,{ass_time(0)},{ass_time(until)},Hook,,0,0,0,,"
          "{\\fad(120,250)\\fscx135\\fscy135\\t(0,220,\\fscx100\\fscy100)}" + t + "\n")
    Path(path).write_text(head + ev, encoding="utf-8")


def render_short(folder, proj, a, b, hook, st, out_path, log=None, tag="s"):
    """Один Shorts 9:16 из сцен a..b с хуком на экране в первые секунды."""
    folder, log = Path(folder), log or (lambda m: None)
    tmp = folder / "shorts" / f"tmp_{tag}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    cast = migrate_cast(proj)
    opts = {"vertical": True, "sub_style": "shorts", "sub_color": st.get("sub_color"),
            "sub_font": st.get("sub_font"), "look": st.get("look"), "grain": st.get("grain"),
            "vignette": st.get("vignette"), "sfx_on": st.get("sfx_on"),
            "sfx_vol": st.get("sfx_vol"), "punch": st.get("punch")}
    clips, dips, t = [], [], 0.0
    for k, sc in enumerate(proj["scenes"][a:b + 1]):
        sid, src = sc["id"], folder / "scenes"
        png = src / f"{sid}.png"
        if not png.exists():
            raise RuntimeError(f"У сцены {a + k + 1} нет картинки")
        shutil.copy(png, tmp / png.name)
        has_audio = bool(sc["narration"].strip()) and (src / f"{sid}.mp3").exists()
        if has_audio:
            shutil.copy(src / f"{sid}.mp3", tmp / f"{sid}.mp3")
        if has_ai(folder, sc):
            shutil.copy(ai_path(folder, sc), tmp / f"{sid}.ai.mp4")
        dur = scene_len(folder, sc)
        hit = bool(sc.get("hit")) and has_audio
        if hit:
            dips.append((t, t + HIT_PAD))
        t += dur
        make_clip(tmp, dict(sc), dur, has_audio, True, st.get("fade"),
                  dict(opts, sub_text=plain_text(sc["narration"], cast),
                       trans=st.get("trans") if k else "", hl=sc.get("hl", "")))
        clips.append(tmp / f"{sid}.mp4")
        log(f"Shorts: сцена {k + 1}/{b - a + 1}")
    lst = tmp / "list.txt"
    lst.write_text("\n".join("file '" + c.as_posix().replace("'", "'\\''") + "'" for c in clips),
                   encoding="utf-8")
    joined, hooked = tmp / "joined.mp4", tmp / "hooked.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined])
    if hook.strip():
        write_hook_ass(hook, tmp / "hook.ass")
        run(["ffmpeg", "-y", "-i", "joined.mp4", "-vf", sub_filter("hook.ass"), "-c:v", "libx264",
             "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "copy", "hooked.mp4"], cwd=tmp)
    else:
        shutil.copy(joined, hooked)
    music = st.get("music")
    if music and Path(music).exists():
        add_music(hooked, out_path, music, st.get("vol", 12), st.get("duck", True), dips)
    else:
        shutil.copy(hooked, out_path)
    shutil.rmtree(tmp, ignore_errors=True)
    return out_path


def shorts_text(proj, items):
    """Названия и описания для всех Shorts в один текстовый файл."""
    tags = " ".join("#" + re.sub(r"\W+", "", t) for t in (proj.get("tags") or [])[:4])
    out = []
    for k, it in enumerate(items, 1):
        out.append(f"=== Shorts {k} ===\nНазвание: {it['title']} #Shorts\n"
                   f"Описание: {it['hook']}. Полное видео: {proj.get('title', '')} "
                   f"(ссылка на канал в профиле)\n#Shorts {tags}\n")
    return "\n".join(out)


# ---------------------------------------------------------------- обложки
def thumb_font(size):
    for name in ("impact.ttf", "Impact.ttf", "arialbd.ttf", "Arial Bold.ttf",
                 "/System/Library/Fonts/Supplemental/Impact.ttf",
                 "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                 "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default(size)


def draw_text_fit(im, text, box, fill, align="center", max_lines=3):
    """Крупный текст с чёрной обводкой, подбирает размер под рамку box=(x1,y1,x2,y2)."""
    d = ImageDraw.Draw(im)
    x1, y1, x2, y2 = box
    text = " ".join(text.upper().split())
    for size in range(int((y2 - y1) * 0.9), 20, -6):
        f = thumb_font(size)
        lines, cur = [], ""
        for w in text.split():
            t = (cur + " " + w).strip()
            if d.textlength(t, font=f) <= x2 - x1 or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
        lh = int(size * 1.08)
        if len(lines) <= max_lines and lh * len(lines) <= y2 - y1 and \
                max(d.textlength(l, font=f) for l in lines) <= x2 - x1:
            break
    sw = max(5, size // 8)
    y = y1 + ((y2 - y1) - lh * len(lines)) // 2
    for l in lines:
        w = d.textlength(l, font=f)
        x = x1 + ((x2 - x1) - w) / 2 if align == "center" else x1
        d.text((x + sw // 2, y + sw), l, font=f, fill=(0, 0, 0), stroke_width=sw,
               stroke_fill=(0, 0, 0))
        d.text((x, y), l, font=f, fill=fill, stroke_width=sw, stroke_fill=(0, 0, 0))
        y += lh


def compose_thumb(folder, idx, text):
    """Из base_idx.png делает thumb_idx.jpg 1280x720 с текстом (без вызовов API)."""
    base = Path(folder) / f"thumb_base_{idx}.png"
    im = ImageOps.fit(Image.open(base).convert("RGB"), (1280, 720), Image.Resampling.LANCZOS)
    if idx == 1:      # яркая картинка: насыщенность, небольшая подпись
        im = ImageEnhance.Color(im).enhance(1.45)
        im = ImageEnhance.Contrast(im).enhance(1.2)
        draw_text_fit(im, text, (60, 520, 1220, 690), (255, 214, 0))
    elif idx == 2:    # крупный текст на затемнённой картинке
        im = ImageEnhance.Brightness(im).enhance(0.5).filter(ImageFilter.GaussianBlur(2))
        draw_text_fit(im, text, (70, 90, 1210, 630), (255, 255, 255))
    else:             # лицо героя: текст слева
        im = ImageEnhance.Color(im).enhance(1.25)
        draw_text_fit(im, text, (50, 120, 700, 600), (255, 70, 60), align="left")
    out = Path(folder) / f"thumb_{idx}.jpg"
    im.save(out, "JPEG", quality=92)
    return out


def make_thumbnails(client, proj, folder, text, log=None):
    """3 обложки: яркая, с крупным текстом, лицо героя. Платных картинок 2, третья из сцены 1."""
    folder = Path(folder)
    style = proj.get("style") or ""
    first = proj["scenes"][0] if proj["scenes"] else None
    topic = first["image_prompt"] if first else (proj.get("title") or "")
    if log:
        log("Обложка 1/3: яркая картинка")
    make_image(client,
               f"YouTube thumbnail background, extremely vivid saturated colors, ultra high "
               f"contrast, dramatic lighting, one strong eye-catching focal point, {style}. "
               f"{topic}. Leave empty space at the bottom. No text, no letters.",
               folder / "thumb_base_1.png", None, log)
    if log:
        log("Обложка 2/3: крупный текст")
    src = folder / "scenes" / f"{first['id']}.png" if first else None
    if src and src.exists():
        shutil.copy(src, folder / "thumb_base_2.png")
    else:
        make_image(client, f"Dramatic cinematic backdrop, {style}. {topic}. No text.",
                   folder / "thumb_base_2.png", None, log)
    if log:
        log("Обложка 3/3: лицо героя")
    ref, hero = None, None
    for h in migrate_cast(proj):
        if h["enabled"]:
            hero = hero or h
            if h["image"] and (folder / h["image"]).exists():
                hero, ref = h, folder / h["image"]
                break
    make_image(client,
               f"Extreme close-up face portrait of the main character, intense emotional "
               f"expression looking at the camera, dramatic rim light, shallow depth of "
               f"field, {style}. {(hero or {}).get('description', '')}. The face is on the right "
               f"side, empty dark space on the left. No text, no letters.",
               folder / "thumb_base_3.png", ref, log)
    return [compose_thumb(folder, i, text) for i in (1, 2, 3)]


# ---------------------------------------------------------------- сборка проекта
def build_project(topic, n, voice, akey, okey, log, lang="Английский (США)", style=None,
                  tone="", pace="calm"):
    lang_name = LANGS.get(lang, LANGS["Английский (США)"])[0]
    lang_code = LANGS.get(lang, LANGS["Английский (США)"])[1]
    base, k = time.strftime("%Y%m%d_%H%M%S"), 0
    folder = OUT_ROOT / base
    while folder.exists():
        k += 1
        folder = OUT_ROOT / f"{base}_{k}"
    d = folder / "scenes"
    d.mkdir(parents=True)
    CUR["folder"] = folder
    log(f"Папка проекта: {folder}")
    log("Claude пишет сценарий...")
    if pace in ("dynamic", "action"):
        # пишем историю обычными сценами и сами режем на кадры: один кадр на каждую фразу
        act = pace == "action"
        n_story = max(3, min(60, round(n * (2.5 if act else 4.5) / 14)))
        data = generate_script(akey, topic, n_story, lang_name, style, tone, "calm")
        data = audit_cast(akey, data, log)
        before = len(data["scenes"])
        data["scenes"] = expand_to_phrases(akey, data["scenes"], data.get("style") or style or "",
                                           log, beats=act)
        log(("Экшен: " if act else "Динамичный ритм: ") + f"{before} сцен -> "
            f"{len(data['scenes'])} кадров " + ("(по одному действию, 2-3 секунды)" if act
                                                 else "(по одному на фразу)"))
    else:
        data = generate_script(akey, topic, n, lang_name, style, tone, pace)
        data = audit_cast(akey, data, log)
    proj = {k: data.get(k) for k in ("title", "description", "tags", "style", "thumb_text")}
    proj["tone"] = tone
    if style:
        proj["style"] = style
    proj["lang"], proj["lang_code"], proj["voice"] = lang, lang_code, voice
    proj["scenes"] = []
    chars = data.get("characters")
    if isinstance(chars, str):
        chars = [{"name": "Hero", "description": chars}] if chars.strip() else []
    cast = []
    for i, c in enumerate((chars or [])[:6], 1):
        if not isinstance(c, dict) or not c.get("description"):
            continue
        g = str(c.get("gender", "")).lower()
        g = g if g in ("male", "female") else ""
        cast.append({"id": f"h{i}", "name": str(c.get("name") or f"Hero {i}")[:20],
                     "description": c["description"], "gender": g, "image": "", "enabled": True,
                     "voice": auto_voice(lang, g, voice, i - 1)})
    proj["cast"] = cast
    log(f"Название: {proj['title']}  |  сцен: {len(data['scenes'])}  |  героев: {len(cast)}")
    oa = OpenAI(api_key=okey)
    for h in cast:
        log(f"Рисую эталонный образ: {h['name']}...")
        try:
            make_character(oa, proj, folder / f"character_{h['id']}.png", h)
            h["image"] = f"character_{h['id']}.png"
            save_project(folder, proj)
        except Exception as e:
            log(f"Образ героя не удался ({str(e)[:90]}), рисую сцены по описанию")
    by_name = {c["name"].strip().lower(): c["id"] for c in cast}
    for i, s in enumerate(data["scenes"], 1):
        sc = new_scene(s["narration"], s["image_prompt"])
        sc["chapter"] = s.get("chapter", "")
        sc["sfx"] = s.get("sfx") if s.get("sfx") in SFX_LIB.values() else ""
        sc["mood"] = s.get("mood") if s.get("mood") in MOODS.values() else ""
        sc["key"] = s.get("key") is True or str(s.get("key")).lower() == "true"
        sc["hit"] = s.get("hit") is True or str(s.get("hit")).lower() == "true"
        sc["hl"] = str(s.get("hl") or "")[:60]
        sc["effect"] = EFFECT_CYCLE[(i - 1) % len(EFFECT_CYCLE)]
        if isinstance(s.get("cast"), list):
            sc["cast"] = [by_name[n.strip().lower()] for n in s["cast"]
                          if isinstance(n, str) and n.strip().lower() in by_name]
        log(f"Сцена {i}/{len(data['scenes'])}: картинка и озвучка")
        refs = char_refs(folder, proj, sc)
        make_image(oa, build_prompt(proj, sc, bool(refs)), d / f"{sc['id']}.png",
                   [r for _, r in refs], log)
        make_scene_voice(sc["narration"], voice, cast, d / f"{sc['id']}.mp3", okey, log,
                         sc.get("mood", ""))
        proj["scenes"].append(sc)
        save_project(folder, proj)
    write_meta(folder, proj)
    log("ГОТОВО: сцены созданы. Откройте вкладку «Монтаж».")
    return folder, proj


def run_batch(ideas, n, voice, akey, okey, log, lang, style, st, check, done_cb=None, tone="",
              pace="calm"):
    """Очередь: для каждой идеи сценарий, картинки, озвучка и (по желанию) сборка видео."""
    results = []
    for k, idea in enumerate(ideas, 1):
        ok, msg = check()
        if not ok:
            log(f"Пакет остановлен: {msg}")
            break
        log(f"=== Видео {k}/{len(ideas)}: {idea[:60]} ===")
        folder, proj = build_project(idea, n, voice, akey, okey, log, lang, style, tone, pace)
        if st is not None:
            render(folder, proj, voice, st, log, okey)
        results.append(folder)
        if done_cb:
            done_cb(folder)
    log(f"ГОТОВО: пакет завершён, видео: {len(results)}")
    return results



# ================================================================ выпуск на YouTube
READY_ROOT_NAME = "Готово к загрузке"
YT_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
YT_PRIVACY = {"Приватное (безопасно)": "private", "По ссылке": "unlisted", "Открытое": "public"}


def final_video(folder):
    """Готовый ролик в папке проекта (горизонтальный в приоритете)."""
    f = Path(folder)
    for n in ("final.mp4", "final_shorts.mp4"):
        if (f / n).exists():
            edit = f / "final_edit.mp4"
            if edit.exists() and edit.stat().st_mtime >= (f / n).stat().st_mtime:
                return edit          # ролик, смонтированный во вкладке «Редактор»
            return f / n
    return None


def youtube_txt(proj):
    ch = make_chapters(proj)
    return (f"НАЗВАНИЕ:\n{proj.get('title', '')}\n\nОПИСАНИЕ:\n{youtube_description(proj)}\n\n"
            f"ТЕГИ:\n{', '.join(proj.get('tags') or [])}\n\nГЛАВЫ:\n"
            + "\n".join(f"{t} {n}" for t, n in ch) + "\n")


def safe_name(t, n=50):
    t = re.sub(r'[\\/:*?"<>|\r\n]+', " ", t or "video").strip()
    return (t[:n].strip() or "video")


def export_ready(folder, proj, log=None):
    """Папка «Готово к загрузке»: видео, обложка, текст для YouTube, субтитры, Shorts."""
    folder = Path(folder)
    vid = final_video(folder)
    if not vid:
        raise RuntimeError("Сначала соберите видео на вкладке «Выпуск»")
    dest = OUT_ROOT / READY_ROOT_NAME / f"{time.strftime('%Y-%m-%d')}_{safe_name(proj.get('title'))}"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(vid, dest / "video.mp4")
    cover = folder / "thumb_1.jpg"
    if cover.exists():
        shutil.copy(cover, dest / "cover.jpg")
    elif proj.get("scenes"):
        png = folder / "scenes" / f"{proj['scenes'][0]['id']}.png"
        if png.exists():
            Image.open(png).convert("RGB").resize((1280, 720)).save(dest / "cover.jpg", quality=92)
    for extra in ("thumb_2.jpg", "thumb_3.jpg", "subtitles.srt"):
        if (folder / extra).exists():
            shutil.copy(folder / extra, dest / extra)
    (dest / "youtube.txt").write_text(youtube_txt(proj), encoding="utf-8")
    sh = folder / "shorts"
    if sh.exists() and list(sh.glob("short_*.mp4")):
        shutil.copytree(sh, dest / "shorts", dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("tmp_*"))
    if log:
        log(f"Готово к загрузке: {dest}")
    return dest


# ---- загрузка через YouTube Data API
def yt_token_file():
    return OUT_ROOT / "youtube_token.json"


def yt_client_file():
    return OUT_ROOT / "youtube_client.json"


def yt_connected():
    return yt_token_file().exists()


def _yt_post(url, data):
    req = urllib.request.Request(url, urllib.parse.urlencode(data).encode(),
                                 {"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError("Google: " + e.read().decode("utf-8", "ignore")[:300])


def yt_login(log=None):
    """Вход в Google через браузер (OAuth, локальный порт). Нужен client_secret.json."""
    import http.server
    j = json.loads(yt_client_file().read_text(encoding="utf-8"))
    c = j.get("installed") or j.get("web")
    if not c:
        raise RuntimeError("Файл не похож на client_secret.json (тип «Приложение для ПК»)")
    box = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            box["code"], box["err"] = q.get("code", [""])[0], q.get("error", [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2>Готово. Закройте вкладку и вернитесь в программу.</h2>"
                             .encode("utf-8"))

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    redirect = f"http://127.0.0.1:{srv.server_port}"
    url = c["auth_uri"] + "?" + urllib.parse.urlencode({
        "client_id": c["client_id"], "redirect_uri": redirect, "response_type": "code",
        "scope": YT_SCOPE, "access_type": "offline", "prompt": "consent"})
    if log:
        log("Открываю браузер для входа в Google…")
    webbrowser.open(url)
    srv.timeout = 300
    srv.handle_request()
    srv.server_close()
    if not box.get("code"):
        raise RuntimeError("Вход не завершён: " + (box.get("err") or "время вышло"))
    tok = _yt_post(c["token_uri"], {"code": box["code"], "client_id": c["client_id"],
                                    "client_secret": c["client_secret"],
                                    "redirect_uri": redirect, "grant_type": "authorization_code"})
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    yt_token_file().write_text(json.dumps(tok), encoding="utf-8")
    return True


def yt_access():
    tok = json.loads(yt_token_file().read_text(encoding="utf-8"))
    if tok.get("expires_at", 0) > time.time():
        return tok["access_token"]
    j = json.loads(yt_client_file().read_text(encoding="utf-8"))
    c = j.get("installed") or j.get("web")
    new = _yt_post(c["token_uri"], {"client_id": c["client_id"],
                                    "client_secret": c["client_secret"],
                                    "refresh_token": tok["refresh_token"],
                                    "grant_type": "refresh_token"})
    tok["access_token"] = new["access_token"]
    tok["expires_at"] = time.time() + int(new.get("expires_in", 3600)) - 60
    yt_token_file().write_text(json.dumps(tok), encoding="utf-8")
    return tok["access_token"]


def yt_upload(video, title, description, tags, privacy="private", thumb=None, publish_at=None,
              log=None, vertical=False):
    """Резумируемая загрузка видео (по 8 МБ), затем обложка. -> ссылка на видео."""
    import http.client
    video = Path(video)
    access = yt_access()
    status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}
    if publish_at:
        status["privacyStatus"], status["publishAt"] = "private", publish_at
    body = {"snippet": {"title": title[:100], "description": description[:4900],
                        "tags": [t for t in (tags or [])][:25], "categoryId": "24"},
            "status": status}
    size = video.stat().st_size
    req = urllib.request.Request(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        json.dumps(body).encode("utf-8"),
        {"Authorization": f"Bearer {access}", "Content-Type": "application/json; charset=UTF-8",
         "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            loc = r.headers["Location"]
    except urllib.error.HTTPError as e:
        raise RuntimeError("YouTube: " + e.read().decode("utf-8", "ignore")[:400])
    u = urllib.parse.urlparse(loc)
    path = u.path + ("?" + u.query if u.query else "")
    chunk, pos, result = 8 * 1024 * 1024, 0, None
    with open(video, "rb") as f:
        while pos < size:
            data = f.read(chunk)
            end = pos + len(data) - 1
            conn = http.client.HTTPSConnection(u.netloc, timeout=300)
            conn.request("PUT", path, data, {"Content-Length": str(len(data)),
                                              "Content-Range": f"bytes {pos}-{end}/{size}",
                                              "Content-Type": "video/mp4"})
            resp = conn.getresponse()
            payload = resp.read()
            conn.close()
            if resp.status in (200, 201):
                result = json.loads(payload.decode("utf-8"))
                pos = size
            elif resp.status == 308:
                pos = end + 1
            else:
                raise RuntimeError(f"YouTube {resp.status}: {payload.decode('utf-8', 'ignore')[:300]}")
            if log:
                log(f"Загрузка на YouTube: {min(pos, size) * 100 // size}%")
    if not result:
        raise RuntimeError("YouTube не подтвердил загрузку")
    vid = result["id"]
    if thumb and Path(thumb).exists():
        try:
            rq = urllib.request.Request(
                f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={vid}",
                Path(thumb).read_bytes(), {"Authorization": f"Bearer {access}",
                                           "Content-Type": "image/jpeg"})
            urllib.request.urlopen(rq, timeout=60).read()
        except Exception as e:
            if log:
                log("Обложку YouTube не принял (нужен подтверждённый канал): " + str(e)[:100])
    return f"https://youtu.be/{vid}"


def upload_project(folder, proj, privacy, publish_at=None, log=None):
    vid = final_video(folder)
    if not vid:
        raise RuntimeError("Нет готового видео")
    return yt_upload(vid, proj.get("title", ""), youtube_description(proj), proj.get("tags"),
                     privacy, folder / "thumb_1.jpg", publish_at, log)


def analyze_my_video(akey, url, lang_name="Russian"):
    """Разбор вышедшего видео: просмотры против других видео канала и советы Claude."""
    info = fetch_reference(url)
    vid, mine, others, note = info["id"], None, [], ""
    try:
        q = urllib.parse.quote(f"https://www.youtube.com/watch?v={vid}", safe="")
        j = json.loads(http_get(f"{OEMBED}?url={q}&format=json"))
        vids = channel_videos(j.get("author_url", ""))["videos"]
        for v in vids:
            if v["id"] == vid:
                mine = v
            else:
                others.append(v)
    except Exception as e:
        note = f"Статистику канала получить не удалось ({str(e)[:80]}), разбираю только само видео."
    stats = ""
    if mine is not None:
        avg = sum(v["views"] for v in others) / len(others) if others else 0
        top = sorted(others, key=lambda v: -v["views"])[:3]
        stats = (f"This video: {mine['views']} views, published {mine['published']}.\n"
                 f"Average views of the other recent videos: {avg:.0f}.\nTop other videos:\n"
                 + "\n".join(f"- {v['title']} ({v['views']} views)" for v in top))
    txt = claude_text(
        akey, f"You are a blunt YouTube growth analyst. Answer in {lang_name}, concise, concrete, "
              "no fluff. Do not invent numbers you were not given.",
        f"Video title: {info['title']}\nChannel: {info['author']}\nLength: {info['seconds']:.0f} s, "
        f"speech pace {info['wpm']} wpm\n{stats}\n\nTranscript start:\n{info['text'][:3500]}\n\n"
        "Give: 1) what the numbers say (is it above or below the channel's norm, if known); "
        "2) the title formula analysis (what works, what is weak); 3) 3 better title options; "
        "4) thumbnail text ideas; 5) hook of the first 30 seconds: verdict and a rewrite; "
        "6) what to change in the NEXT video. Mark clearly what is a guess.", 2500, "аналитик")
    return (note + "\n\n" if note else "") + txt


# ---- канал с нуля
def channel_plan(akey, niche, audience, lang_name):
    txt = claude_text(
        akey, "You are a YouTube channel strategist. Return ONLY JSON.",
        f"Niche: {niche}\nTarget audience: {audience or 'general'}\nVideo language: {lang_name}\n"
        "Plan a new faceless YouTube channel from zero. JSON keys:\n"
        "names: 5 objects {name, handle, why} (handle without @, latin, short),\n"
        "about: channel About text in the video language, 600-900 chars, with keywords,\n"
        "keywords: 12 channel keywords,\n"
        "avatar_prompt: English prompt for a simple bold square avatar/logo without text,\n"
        "banner_prompt: English prompt for a wide channel banner, key content in the center, "
        "no text,\n"
        "videos: 10 objects {title, hook, idea} for the first 10 videos in the video language, "
        "ordered so the first 3 are the most clickable,\n"
        "schedule: recommended posting schedule (string, Russian),\n"
        "roadmap: 8-10 objects {step, goal, how} in Russian, from channel creation to monetization "
        "(general steps only; tell to verify current YouTube Partner Program thresholds in "
        "YouTube Studio, do not state exact numbers as certain),\n"
        "mistakes: 5 typical beginner mistakes for this niche (Russian strings).", 6000, "стратег")
    return parse_json_text(txt)


def channel_text(plan):
    out = ["НАЗВАНИЯ КАНАЛА"]
    for n in plan.get("names", []):
        out.append(f"  {n.get('name')}  (@{n.get('handle')}): {n.get('why', '')}")
    out += ["", "ОПИСАНИЕ КАНАЛА (About)", plan.get("about", ""), "",
            "КЛЮЧЕВЫЕ СЛОВА", ", ".join(plan.get("keywords", [])), "", "ПЕРВЫЕ 10 ВИДЕО"]
    for i, v in enumerate(plan.get("videos", []), 1):
        out.append(f"  {i}. {v.get('title')}\n     Хук: {v.get('hook', '')}\n     {v.get('idea', '')}")
    out += ["", "РАСПИСАНИЕ ПУБЛИКАЦИЙ", str(plan.get("schedule", "")), "", "ПУТЬ К МОНЕТИЗАЦИИ"]
    for i, r in enumerate(plan.get("roadmap", []), 1):
        out.append(f"  Шаг {i}. {r.get('step')}\n     Цель: {r.get('goal', '')}\n     Как: {r.get('how', '')}")
    out += ["", "ТИПИЧНЫЕ ОШИБКИ НОВИЧКОВ"] + [f"  - {m}" for m in plan.get("mistakes", [])]
    out += ["", "Условия монетизации YouTube меняются: проверьте актуальные пороги в YouTube Studio."]
    return "\n".join(out)


def channel_art(okey, plan, folder, log=None):
    """Аватар 800x800 и баннер 2560x1440 (важное в центре, безопасная зона 1546x423)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    oa = OpenAI(api_key=okey)
    if log:
        log("Рисую аватар…")
    make_image(oa, plan.get("avatar_prompt", "") + ". Simple bold centered emblem, flat clean "
               "background, no text, no letters.", folder / "avatar_raw.png", None, log)
    im = Image.open(folder / "avatar_raw.png").convert("RGB")
    w, h = im.size
    m = min(w, h)
    im.crop(((w - m) // 2, (h - m) // 2, (w + m) // 2, (h + m) // 2)).resize((800, 800)).save(
        folder / "avatar.png")
    if log:
        log("Рисую баннер…")
    make_image(oa, plan.get("banner_prompt", "") + ". Wide panoramic composition, the main "
               "subject centered, calm edges, no text, no letters.", folder / "banner_raw.png",
               None, log)
    im = Image.open(folder / "banner_raw.png").convert("RGB")
    w, h = im.size
    ch = int(w * 9 / 16)
    top = (h - ch) // 2
    im.crop((0, top, w, top + ch)).resize((2560, 1440)).save(folder / "banner.png")
    return folder / "avatar.png", folder / "banner.png"


# ---- расписание
def sched_file():
    return OUT_ROOT / "schedule.json"


def sched_load():
    try:
        return json.loads(sched_file().read_text(encoding="utf-8"))
    except Exception:
        return []


def sched_save(items):
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    sched_file().write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def sched_due(items, now=None):
    now = now or datetime.datetime.now()
    for it in items:
        if it.get("status") == "ждёт":
            try:
                if datetime.datetime.fromisoformat(it["when"]) <= now:
                    return it
            except ValueError:
                it["status"] = "ошибка: неверная дата"
    return None


def script_topic(text, as_script):
    if not as_script:
        return text
    return ("Use this exact text as the narration, word for word. Do not rewrite, shorten or add "
            "anything; only split it into scenes and describe the pictures:\n\n" + text)


def sched_job(it, P, log):
    """Готовит видео по записи расписания (вызывается в рабочем потоке)."""
    text = it["topic"]
    n = P["n"]
    if it.get("script"):
        n = max(3, min(60, len(text.split()) // 45 or 3))
    folder, proj = build_project(script_topic(text, it.get("script")), n, P["voice"], P["akey"],
                                 P["okey"], log, P["lang"], P["style"], P["tone"], P["pace"])
    render(folder, proj, P["voice"], P["st"], log, P["okey"])
    dest = export_ready(folder, proj, log)
    link = ""
    if it.get("upload") and yt_connected():
        link = upload_project(folder, proj, "private", None, log)
    return str(dest), link


# ================================================================ музыкальная ниша
MUSIC_GENRES = {
    "Lo-Fi / Chill": {"ai": "lo-fi hip hop beat, dusty drums, warm Rhodes keys, vinyl crackle, "
                            "mellow jazzy chords, 75 bpm",
                      "art": "cozy night room with a desk lamp and rain on the window, lo-fi anime "
                             "illustration, warm purple and orange palette",
                      "tags": "lofi, chill, study music, relax, beats", "preset": "Lo-Fi"},
    "Phonk / Drift": {"ai": "dark drift phonk, heavy distorted 808 bass, cowbell melody, "
                            "aggressive memphis vocals chops without words, 140 bpm",
                      "art": "night drift car with neon smoke on an empty highway, dark red and "
                             "black palette, cinematic",
                      "tags": "phonk, drift phonk, bass boosted, car music", "preset": "Phonk"},
    "Synthwave / Retro": {"ai": "retro synthwave, analog arpeggios, gated reverb drums, neon "
                                "nostalgic 80s mood, 100 bpm",
                          "art": "retro neon sunset grid, palm trees and a sports car, synthwave "
                                 "style, pink and cyan palette",
                          "tags": "synthwave, retrowave, 80s, outrun", "preset": "Без эффектов"},
    "Deep House / Club": {"ai": "deep house groove, warm sub bass, soft pads, shuffled hi-hats, "
                                "late night club vibe, 122 bpm",
                          "art": "dark club with blue light beams and silhouettes, abstract, "
                                 "deep blue palette",
                          "tags": "deep house, house music, club, dj mix", "preset": "Без эффектов"},
    "Ambient / Sleep": {"ai": "ambient sleep music, slow evolving pads, soft piano, very calm, "
                              "no percussion",
                        "art": "starry night sky over a calm lake, soft blue gradients, dreamy",
                        "tags": "ambient, sleep music, relaxing, meditation", "preset": "Без эффектов"},
    "Cinematic / Epic": {"ai": "epic cinematic orchestral, big drums, rising strings and brass, "
                               "heroic and emotional",
                         "art": "lone hero standing on a cliff at dawn, epic fantasy landscape, "
                                "golden light",
                         "tags": "epic music, cinematic, orchestral, trailer music", "preset": "Без эффектов"},
}
# скорость (как у пластинки: меняет и тон), доп. сдвиг тона, эхо, шум винила, бас
MUSIC_PRESETS = {
    "Без эффектов": {"speed": 1.0, "pitch": 0.0, "reverb": False, "vinyl": False, "bass": 0},
    "Slowed + Reverb": {"speed": 0.85, "pitch": 0.0, "reverb": True, "vinyl": False, "bass": 0},
    "Nightcore": {"speed": 1.2, "pitch": 0.0, "reverb": False, "vinyl": False, "bass": 0},
    "Lo-Fi": {"speed": 0.93, "pitch": 0.0, "reverb": False, "vinyl": True, "bass": 0},
    "Phonk": {"speed": 1.0, "pitch": -1.0, "reverb": True, "vinyl": False, "bass": 6},
}
LEGAL_SOURCES = [
    ("Библиотека аудио YouTube (бесплатно)", "https://www.youtube.com/audiolibrary"),
    ("Pixabay Music (бесплатно, без атрибуции)", "https://pixabay.com/music/"),
    ("Free Music Archive (лицензии Creative Commons)", "https://freemusicarchive.org/"),
    ("Incompetech, Кевин МакЛауд (CC BY)", "https://incompetech.com/music/royalty-free/"),
    ("Epidemic Sound (платная подписка)", "https://www.epidemicsound.com/"),
]


def audio_rate(path):
    try:
        out = run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                   "stream=sample_rate", "-of", "default=nw=1:nk=1", path])
        return int(out.strip())
    except Exception:
        return 44100


def music_filter(sr, speed=1.0, pitch=0.0, reverb=False, bass=0, fade=(0.0, 0.0), dur=0.0):
    """Цепочка эффектов. speed меняет и скорость, и тон (как пластинка), pitch добавляет сдвиг тона
    без изменения скорости."""
    r = max(0.5, min(float(speed), 2.0)) * 2 ** (float(pitch) / 12)
    f = []
    if abs(r - 1) > 1e-3:
        f += [f"asetrate={sr * r:.2f}", f"aresample={sr}"]
        comp = 1 / 2 ** (float(pitch) / 12)       # скорость задаётся только speed
        if abs(comp - 1) > 1e-3:
            f.append(f"atempo={comp:.5f}")
    if bass:
        f.append(f"bass=g={float(bass):.1f}")
    if reverb:
        f.append("aecho=0.8:0.9:50|100|190:0.35|0.28|0.2")
    if fade[0] > 0:
        f.append(f"afade=t=in:st=0:d={fade[0]:.2f}")
    if fade[1] > 0 and dur > fade[1] * 2:
        f.append(f"afade=t=out:st={dur - fade[1]:.2f}:d={fade[1]:.2f}")
    return ",".join(f) or "anull"


def render_music(src, out, speed=1.0, pitch=0.0, reverb=False, vinyl=False, bass=0,
                 minutes=0.0, log=None):
    """Эффекты, шум винила, выравнивание громкости под YouTube и (по желанию) повтор до N минут."""
    src, out = Path(src), Path(out)
    sr = audio_rate(src)
    d0 = audio_duration(src)
    new_len = d0 / max(speed, 0.01)
    loops, total = 0, new_len
    if minutes and minutes * 60 > new_len * 1.05:
        total = minutes * 60
        loops = int(-(-total // new_len)) - 1
    chain = music_filter(sr, speed, pitch, reverb, bass, (1.0, 2.5), total)
    ins = (["-stream_loop", str(loops)] if loops else []) + ["-i", src]
    if vinyl:
        flt = (f"[0:a]{chain}[a];anoisesrc=c=pink:a=0.02:r={sr},highpass=f=1200,lowpass=f=8000,"
               f"volume=0.5[n];[a][n]amix=inputs=2:duration=first:dropout_transition=0,"
               f"loudnorm=I=-14:TP=-1.5:LRA=11[o]")
    else:
        flt = f"[0:a]{chain},loudnorm=I=-14:TP=-1.5:LRA=11[o]"
    codec = ["-c:a", "libmp3lame", "-b:a", "192k"] if out.suffix == ".mp3" else ["-c:a", "pcm_s16le"]
    cut = ["-t", f"{total:.2f}"] if loops else []
    run(["ffmpeg", "-y", *ins, "-filter_complex", flt, "-map", "[o]", "-ar", "44100", *cut,
         *codec, out])
    return out


def make_music_cover(title, artist, genre_text, out, bg=None, vertical=False):
    """Обложка: своя картинка / картинка ИИ или градиент, сверху название и жанр."""
    W, H = (1080, 1920) if vertical else (1920, 1080)
    if bg and Path(bg).exists():
        im = ImageOps.fit(Image.open(bg).convert("RGB"), (W, H), Image.Resampling.LANCZOS)
        im = ImageEnhance.Brightness(im).enhance(0.62)
    else:
        im = Image.new("RGB", (W, H))
        dr = ImageDraw.Draw(im)
        seed = sum(map(ord, title + genre_text)) % 360
        c1 = tuple(int(v) for v in ImageColor_hsv(seed, 0.55, 0.30))
        c2 = tuple(int(v) for v in ImageColor_hsv((seed + 50) % 360, 0.6, 0.08))
        for y in range(H):
            t = y / H
            dr.line([(0, y), (W, y)], fill=tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3)))
    box_t = (int(W * 0.08), int(H * 0.30), int(W * 0.92), int(H * 0.62))
    draw_text_fit(im, title, box_t, (255, 255, 255), align="center", max_lines=3)
    sub = genre_text + (f"   ·   {artist}" if artist else "")
    draw_text_fit(im, sub, (int(W * 0.1), int(H * 0.66), int(W * 0.9), int(H * 0.76)),
                  (255, 214, 0), align="center", max_lines=1)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "PNG")
    return Path(out)


def ImageColor_hsv(h, s_, v):
    import colorsys
    r, g, b = colorsys.hsv_to_rgb(h / 360, s_, v)
    return r * 255, g * 255, b * 255


def render_music_video(audio, cover, out, vertical=False, wave=True, log=None):
    """Картинка + звук в MP4 для YouTube: медленный наезд и волна звука."""
    W, H = (1080, 1920) if vertical else (1920, 1080)
    dur = audio_duration(audio)
    zoom = dur <= 600
    fps = 25 if zoom or wave else 5
    bg = f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    if zoom:
        bg += f",zoompan=z='min(zoom+0.00025,1.15)':d=1:s={W}x{H}:fps={fps}"
    bg += ",format=yuv420p[bg]"
    if wave:
        wh = 150 if not vertical else 220
        flt = (f"{bg};[1:a]showwaves=s={W}x{wh}:mode=cline:colors=white@0.85:rate={fps},"
               f"format=yuva420p[w];[bg][w]overlay=0:{H - wh - int(H * 0.05)}:shortest=1[v]")
    else:
        flt = bg.replace("[bg]", "[v]")
    run(["ffmpeg", "-y", "-loop", "1", "-framerate", str(fps), "-i", cover, "-i", audio,
         "-filter_complex", flt, "-map", "[v]", "-map", "1:a", "-shortest", "-c:v", "libx264",
         "-preset", "veryfast", "-tune", "stillimage", "-crf", "24", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out])
    return Path(out)


def music_seo(akey, title, artist, genre, genre_text, credit):
    """Английские названия, описание и теги. Без ключа Claude используется шаблон."""
    credit = (credit or "").strip()
    credit_block = f"\n\n🎼 Music credit:\n{credit}" if credit else ""
    tags = MUSIC_GENRES.get(genre, {}).get("tags", "music")
    base = {"titles": [f"{title} [{genre_text}]", f"{artist} - {title} ({genre_text} Mix)",
                       f"{title} | {genre_text} Music for Focus & Relax"],
            "description": f"🎵 {title}" + (f" by {artist}" if artist else "") +
            f"\n🎧 {genre_text}\n\nPut on your headphones, drop a like and subscribe for new "
            f"releases every week.{credit_block}",
            "tags": [t.strip() for t in tags.split(",")]}
    if not akey:
        return base
    try:
        txt = claude_text(
            akey, "You are a YouTube music-channel SEO expert. Return ONLY JSON in English.",
            f"Track title: {title}\nArtist/channel: {artist}\nGenre: {genre_text}\n"
            "Write 3 click-worthy video titles (max 70 chars, no clickbait lies), a description "
            "(120-180 words, 3 short paragraphs, a call to subscribe, no false claims about the "
            "original artist, do not invent license text) and 15 tags.\n"
            'JSON: {"titles":[str],"description":str,"tags":[str]}', 1500, "SEO музыки")
        d = parse_json_text(txt)
        desc = str(d.get("description", "")).strip() or base["description"]
        if credit and credit not in desc:
            desc += credit_block
        return {"titles": [str(t) for t in d.get("titles", [])][:3] or base["titles"],
                "description": desc,
                "tags": [str(t) for t in d.get("tags", [])][:20] or base["tags"]}
    except Exception:
        return base


def build_music(o, akey, okey, fkey, log):
    """Весь выпуск трека: источник, эффекты, длина, обложка, видео, SEO, записка о правах."""
    src_kind = o.get("source", "file")
    if src_kind == "file":
        if not o.get("rights"):
            raise RuntimeError("Подтвердите, что у вас есть права на этот трек "
                               "(свой, лицензия или royalty-free).")
        if not o.get("path") or not Path(o["path"]).exists():
            raise RuntimeError("Выберите аудиофайл.")
    base, k = time.strftime("%Y%m%d_%H%M%S"), 0
    folder = OUT_ROOT / f"music_{base}"
    while folder.exists():
        k += 1
        folder = OUT_ROOT / f"music_{base}_{k}"
    folder.mkdir(parents=True)
    log(f"Папка музыки: {folder}")
    genre = o.get("genre", "Lo-Fi / Chill")
    gdef = MUSIC_GENRES.get(genre, MUSIC_GENRES["Lo-Fi / Chill"])
    source = folder / "source.wav"
    if src_kind == "ai":
        if not fkey:
            raise RuntimeError("Для музыки ИИ нужен ключ fal.ai.")
        log("ИИ создаёт оригинальный трек (около минуты)...")
        raw = folder / "ai_track.mp3"
        fal_audio(fkey, f"{gdef['ai']}. Instrumental, no vocals, high quality mix.",
                  o.get("ai_seconds", 120), raw)
        run(["ffmpeg", "-y", "-i", raw, "-ar", "44100", "-ac", "2", source])
        credit = o.get("credit") or "Original music generated with AI (Stable Audio)"
    elif src_kind == "lib":
        lib = HERE / "music" / MUSIC_LIB.get(o.get("lib", ""), "")
        if not lib.is_file():
            raise RuntimeError("Выберите трек из библиотеки.")
        run(["ffmpeg", "-y", "-i", lib, "-ar", "44100", "-ac", "2", source])
        credit = o.get("credit") or "Music: NBS SOFT built-in library (synthesized, royalty-free)"
    else:
        run(["ffmpeg", "-y", "-i", o["path"], "-ar", "44100", "-ac", "2", source])
        credit = o.get("credit", "")
    pr = {k2: o.get(k2, MUSIC_PRESETS["Без эффектов"][k2]) for k2 in MUSIC_PRESETS["Без эффектов"]}
    log("Применяю эффекты и выравниваю громкость...")
    mp3 = folder / "track.mp3"
    render_music(source, mp3, pr["speed"], pr["pitch"], pr["reverb"], pr["vinyl"], pr["bass"],
                 o.get("minutes", 0), log)
    title = o.get("title") or "Untitled"
    artist, gtext = o.get("artist", ""), o.get("genre_text") or genre.split("/")[0].strip()
    bg = o.get("cover_image")
    if o.get("cover_ai") and okey:
        log("Рисую обложку (ИИ)...")
        try:
            bgp = folder / "cover_bg.png"
            make_image(OpenAI(api_key=okey), f"{gdef['art']}. No text, no letters, no watermark.", bgp)
            bg = bgp
        except Exception as e:
            log(f"Обложка ИИ не удалась ({str(e)[:80]}), делаю градиент")
    cover = make_music_cover(title, artist, gtext, folder / "cover.png", bg, o.get("vertical", False))
    video = None
    if o.get("video", True):
        log("Собираю видео для YouTube...")
        video = render_music_video(mp3, cover, folder / "video.mp4", o.get("vertical", False),
                                   o.get("wave", True), log)
    seo = music_seo(akey, title, artist, genre, gtext, credit)
    (folder / "seo.txt").write_text(
        "TITLES:\n" + "\n".join(seo["titles"]) + f"\n\nDESCRIPTION:\n{seo['description']}\n\n"
        "TAGS:\n" + ", ".join(seo["tags"]) + "\n", encoding="utf-8")
    (folder / "rights.txt").write_text(
        f"Источник: {src_kind}\nФайл: {o.get('path', '')}\nПодтверждение прав: "
        f"{'да' if o.get('rights') or src_kind != 'file' else 'нет'}\nЛицензия/кредит: {credit}\n"
        f"Дата: {time.strftime('%Y-%m-%d %H:%M')}\n", encoding="utf-8")
    log("ГОТОВО: трек, обложка, видео и текст для YouTube сохранены.")
    return {"folder": folder, "audio": mp3, "cover": cover, "video": video, "seo": seo}


# ================================================================ сценарист
def claude_text(api_key, system, user, max_tokens=4000, what="сценарист"):
    client = anthropic.Anthropic(api_key=api_key)
    msg = client.messages.create(model=CLAUDE_MODEL, max_tokens=max_tokens, system=system,
                                 messages=[{"role": "user", "content": user}])
    try:
        u = msg.usage
        spend(u.input_tokens * CLAUDE_IN_PER_TOKEN + u.output_tokens * CLAUDE_OUT_PER_TOKEN, what)
    except Exception:
        spend(0.03, what)
    return "".join(b.text for b in msg.content if b.type == "text").strip()


def _repair_json(t):
    """Чинит типичные огрехи ответа ИИ: кавычки внутри строк, лишние запятые, обрыв в конце."""
    out, ins, esc, stack = [], False, False, []
    n = len(t)
    for i, ch in enumerate(t):
        if ins:
            if esc:
                esc = False
                out.append(ch)
            elif ch == "\\":
                esc = True
                out.append(ch)
            elif ch == '"':
                j = i + 1
                while j < n and t[j] in " \t\r\n":
                    j += 1
                if j >= n or t[j] in ",:}]":
                    ins = False
                    out.append(ch)
                else:
                    out.append('\\"')
            elif ch == "\n":
                out.append("\\n")
            else:
                out.append(ch)
        else:
            if ch == '"':
                ins = True
            elif ch in "{[":
                stack.append("}" if ch == "{" else "]")
            elif ch in "}]" and stack:
                stack.pop()
            out.append(ch)
    if ins:
        out.append('"')
    r = "".join(out)
    r = re.sub(r",\s*([}\]])", r"\1", r)
    return r + "".join(reversed(stack))


def parse_json_text(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text, strict=False)
    except ValueError:
        pass
    m = re.search(r"[\[{].*[\]}]", text, flags=re.S)
    cand = m.group(0) if m else text
    try:
        return json.loads(cand, strict=False)
    except ValueError:
        pass
    try:
        return json.loads(_repair_json(cand), strict=False)
    except ValueError:
        i = text.find("{")
        return json.loads(_repair_json(text[i:] if i >= 0 else text), strict=False)


def generate_ideas(api_key, theme, n, lang_name, series=False, tone=""):
    """10 идей или серия связанных историй. Возвращает [{title, hook, prompt}]."""
    sysmsg = ("You are a YouTube storytelling showrunner. Return ONLY valid JSON, no markdown. "
              f"Titles and hooks are written in {lang_name}; every 'prompt' and the 'bible' are "
              "written in English.")
    extra = f"\nGenre and tone guidance: {tone}" if tone else ""
    if not series:
        user = (f"Theme / niche: {theme}{extra}\nInvent {n} different story ideas for faceless "
                "narrated videos. Each must have a scroll-stopping title, a one-sentence hook, "
                "and an English 'prompt' of 2-3 sentences: setting, main character, conflict "
                "and a twist.\nJSON: {\"ideas\": [{\"title\": str, \"hook\": str, "
                "\"prompt\": str}]}")
        data = parse_json_text(claude_text(api_key, sysmsg, user, 8000, "идеи"))
        out = [{"title": str(i.get("title", ""))[:120], "hook": str(i.get("hook", ""))[:240],
                "prompt": str(i.get("prompt", ""))} for i in data.get("ideas", []) if i.get("prompt")]
        if not out:
            raise ValueError("Claude не придумал идей, попробуйте другую тему")
        return out
    user = (f"Theme / niche: {theme}{extra}\nDesign a connected series of {n} episodes with one "
            "world and recurring characters. Give a short 'bible' (world, tone, recurring "
            "characters with fixed looks and names) and for each episode a title, a one-sentence "
            "hook and an English 'prompt' (2-3 sentences) that moves the overall plot forward. "
            "Episodes end on a hook for the next one, the last one is a finale.\n"
            "JSON: {\"series_title\": str, \"bible\": str, \"episodes\": [{\"title\": str, "
            "\"hook\": str, \"prompt\": str}]}")
    data = parse_json_text(claude_text(api_key, sysmsg, user, 8000, "серия"))
    eps = [e for e in data.get("episodes", []) if e.get("prompt")]
    if not eps:
        raise ValueError("Claude не вернул серии, попробуйте ещё раз")
    bible, name, out = str(data.get("bible", "")), str(data.get("series_title", "")), []
    for k, e in enumerate(eps, 1):
        prev = "; ".join(str(x.get("title", "")) for x in eps[:k - 1])
        end = ("Deliver a satisfying finale that resolves the series." if k == len(eps)
               else "End on a cliffhanger that leads into the next episode.")
        prompt = (f"SERIES '{name}', episode {k} of {len(eps)}. Series bible (keep names, looks "
                  f"and tone exactly consistent): {bible} "
                  + (f"Earlier episodes: {prev}. " if prev else "")
                  + f"This episode: {e['prompt']} {end}")
        out.append({"title": f"{k}. {e.get('title', '')}"[:120],
                    "hook": str(e.get("hook", ""))[:240], "prompt": prompt})
    return out


def develop_idea(api_key, rough, lang_name, tone=""):
    """ИИ-сценарист: превращает набросок в проработанный план истории (по-английски)."""
    extra = f" Genre and tone guidance: {tone}" if tone else ""
    return claude_text(
        api_key,
        "You are a senior story editor for YouTube narrated videos. Reply in English, plain text.",
        f"Develop this rough idea into a tight story brief of 150-220 words: logline, 1-3 "
        f"recurring characters (name, age, look), setting, the hook of the first 10 seconds, "
        f"escalation beats, a surprising twist and an ending. The audience speaks {lang_name}."
        f"{extra}\n\nRough idea:\n{rough}", 1500, "доработка идеи")


def youtube_id(url):
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/embed/|/live/)([A-Za-z0-9_-]{11})", url or "")
    return m.group(1) if m else None


def get_transcript(vid):
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        raise RuntimeError("модуль youtube-transcript-api не установлен")
    langs = ["ru", "en", "uk", "kk", "es", "de", "fr", "pt", "hi", "ar"]

    def pull(x, k):
        return getattr(x, k, None) if not isinstance(x, dict) else x.get(k)
    try:
        data = list(YouTubeTranscriptApi().fetch(vid, languages=langs))
    except AttributeError:
        data = YouTubeTranscriptApi.get_transcript(vid, languages=langs)
    text = " ".join(str(pull(x, "text") or "") for x in data)
    last = data[-1] if data else None
    dur = float((pull(last, "start") or 0) + (pull(last, "duration") or 0)) if last else 0.0
    return text, dur


OEMBED = "https://www.youtube.com/oembed"


# ================================================================ анализ канала
BROWSER_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/120 Safari/537.36",
              "Accept-Language": "en-US,en;q=0.8"}
CHANNEL_RSS = "https://www.youtube.com/feeds/videos.xml?channel_id={}"


def http_get(url, timeout=25):
    req = urllib.request.Request(url, headers=BROWSER_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def channel_id_from(url):
    """ID канала из ссылки: /channel/UC..., @имя, /c/имя или /user/имя."""
    url = url.strip()
    m = re.search(r"(UC[\w-]{22})", url) if ("/channel/" in url or re.fullmatch(r"UC[\w-]{22}", url)) else None
    if m:
        return m.group(1)
    if not re.match(r"https?://", url):
        url = "https://www.youtube.com/" + url.lstrip("/")
    if "youtube.com" not in url and "youtu.be" not in url:
        raise ValueError("Вставьте ссылку на канал YouTube (youtube.com/@имя)")
    html = http_get(url)
    for pat in (r'"externalId":"(UC[\w-]{22})"',
                r'rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"',
                r'"channelId":"(UC[\w-]{22})"', r'channel_id=(UC[\w-]{22})'):
        m = re.search(pat, html)
        if m:
            return m.group(1)
    raise ValueError("Не нашёл канал по этой ссылке. Откройте канал и скопируйте адрес вида "
                     "youtube.com/@имя")


def channel_videos(url):
    """Последние видео канала с просмотрами (открытая RSS-лента YouTube, до 15 штук)."""
    import xml.etree.ElementTree as ET
    cid = channel_id_from(url)
    root = ET.fromstring(http_get(CHANNEL_RSS.format(cid)))
    ns = {"a": "http://www.w3.org/2005/Atom", "m": "http://search.yahoo.com/mrss/",
          "y": "http://www.youtube.com/xml/schemas/2015"}
    name = (root.findtext("a:author/a:name", default="", namespaces=ns) or "").strip()
    out = []
    for e in root.findall("a:entry", ns):
        st = e.find("m:group/m:community/m:statistics", ns)
        views = int(st.get("views", "0")) if st is not None else 0
        out.append({"id": e.findtext("y:videoId", default="", namespaces=ns),
                    "title": (e.findtext("a:title", default="", namespaces=ns) or "").strip(),
                    "published": (e.findtext("a:published", default="", namespaces=ns) or "")[:10],
                    "views": views})
    if not out:
        raise RuntimeError("У канала не нашлось видео")
    out.sort(key=lambda v: v["views"], reverse=True)
    return {"id": cid, "name": name, "videos": out}


def analyze_channel(api_key, url, n, lang_name, tone="", info=None):
    """Разбор канала: что у него заходит лучше всего и n НОВЫХ идей в том же духе.
    Возвращает ([{title, hook, prompt}], текст разбора)."""
    ch = info or channel_videos(url)
    lines = "\n".join(f"{v['views']:>9} views | {v['published']} | {v['title']}"
                      for v in ch["videos"])
    sysmsg = ("You are a YouTube growth analyst and storytelling showrunner. Return ONLY valid "
              f"JSON, no markdown. 'summary', titles and hooks are written in {lang_name}; every "
              "'prompt' is written in English.")
    extra = f"\nGenre and tone guidance: {tone}" if tone else ""
    user = (f"Channel: {ch['name']}\nLatest videos sorted by views:\n{lines}{extra}\n\n"
            "1) In 'summary' (5-8 short lines) explain which topics, title formulas and emotions "
            "give the most views and what underperforms.\n"
            f"2) Invent {n} NEW, original story ideas for the same niche that follow the winning "
            "patterns but do NOT copy any listed video. Each has a scroll-stopping title, a "
            "one-sentence hook, and an English 'prompt' of 2-3 sentences (setting, main "
            "character, conflict, twist).\n"
            "JSON: {\"summary\": str, \"ideas\": [{\"title\": str, \"hook\": str, "
            "\"prompt\": str}]}")
    data = parse_json_text(claude_text(api_key, sysmsg, user, 8000, "анализ канала"))
    out = [{"title": str(i.get("title", ""))[:120], "hook": str(i.get("hook", ""))[:240],
            "prompt": str(i.get("prompt", ""))} for i in data.get("ideas", []) if i.get("prompt")]
    if not out:
        raise ValueError("Claude не придумал идей, попробуйте ещё раз")
    top = "; ".join(f"{v['title'][:50]} ({v['views']:,})".replace(",", " ")
                    for v in ch["videos"][:3])
    note = (f"Канал: {ch['name']}. Топ по просмотрам: {top}.\n"
            + str(data.get("summary", "")).strip())
    return out, note


# ================================================================ ИИ-редактор и хуки
def edit_script(api_key, scenes, title, lang_name, tone=""):
    """Второй проход: Claude ищет слабый хук, воду и провисания, переписывает такие сцены.
    Возвращает {"changes": {индекс: новый текст}, "notes": [str], "suspense": int, "verdict": str}"""
    body = "\n".join(f"[{i}] {sc['narration'].strip()}" for i, sc in enumerate(scenes, 1))
    sysmsg = ("You are a ruthless senior YouTube story editor. Return ONLY valid JSON, no "
              f"markdown. All text you write is in {lang_name}.")
    extra = f"\nGenre and tone guidance: {tone}" if tone else ""
    user = (f"Title: {title}{extra}\n\nScript, {len(scenes)} scenes, numbered:\n{body}\n\n"
            "Find: a weak or slow hook in scene 1, boring or repetitive passages, filler, a "
            "sagging middle, flat transitions and a weak ending. Also check that at least "
            "25% of the scenes end with an open loop that makes the viewer ask 'what happens "
            "next?' (a question, a surprising detail, a threat, a promise of reveal).\n"
            "Rewrite ONLY the scenes that need it. Rules: keep the scene count and order; keep "
            "each scene's meaning and facts; keep the length within +-20%; keep the language; "
            "keep dialogue lines in the exact format `Name: words` with the same names, each on "
            "its own line; never add stage directions.\n"
            "JSON: {\"verdict\": \"1-2 sentences about overall quality\", "
            "\"suspense_percent\": int (share of scenes with an open loop AFTER your edits), "
            "\"changes\": [{\"scene\": int, \"narration\": str, \"why\": \"short reason\"}]}")
    data = parse_json_text(claude_text(api_key, sysmsg, user, 12000, "редактор"))
    changes, notes = {}, []
    for c in data.get("changes", []) if isinstance(data, dict) else []:
        try:
            i = int(c.get("scene"))
        except (TypeError, ValueError):
            continue
        txt = str(c.get("narration") or "").strip()
        if 1 <= i <= len(scenes) and txt and txt != scenes[i - 1]["narration"].strip():
            changes[i - 1] = txt
            notes.append(f"Сцена {i}: {str(c.get('why', ''))[:140]}")
    try:
        susp = int(data.get("suspense_percent", 0))
    except (TypeError, ValueError):
        susp = 0
    return {"changes": changes, "notes": notes, "suspense": susp,
            "verdict": str(data.get("verdict", "")) if isinstance(data, dict) else ""}


HOOK_KINDS = ["shocking fact", "provocative question", "cold open in the middle of the action",
              "bold claim or warning", "mystery tease"]


def hook_options(api_key, scenes, title, lang_name, tone=""):
    """5 вариантов начала (сцена 1) для первых 3-5 секунд: [{kind, text}]."""
    first = "\n".join(f"[{i}] {sc['narration'].strip()}" for i, sc in enumerate(scenes[:3], 1))
    sysmsg = ("You are a YouTube retention expert. Return ONLY valid JSON, no markdown. "
              f"Write in {lang_name}.")
    extra = f"\nGenre and tone guidance: {tone}" if tone else ""
    user = (f"Title: {title}{extra}\nFirst scenes of the script:\n{first}\n\n"
            "Write 5 alternative openings that can REPLACE scene 1. The first spoken sentence "
            "must grab in 3-5 seconds (max 14 words). The five variants use these styles, one "
            f"each: {'; '.join(HOOK_KINDS)}. Every variant is 2-3 sentences, keeps the facts "
            "needed by scene 2, and does not spoil the ending. Plain narration, no stage "
            "directions.\nJSON: {\"hooks\": [{\"kind\": \"short label in "
            f"{lang_name}\", \"text\": str}}]}}")
    data = parse_json_text(claude_text(api_key, sysmsg, user, 3000, "хуки"))
    out = [{"kind": str(h.get("kind", ""))[:40], "text": str(h.get("text", "")).strip()}
           for h in (data.get("hooks", []) if isinstance(data, dict) else []) if h.get("text")]
    if not out:
        raise ValueError("Claude не вернул вариантов, попробуйте ещё раз")
    return out[:5]



def fetch_reference(url):
    """Название и субтитры публичного видео (само видео не скачивается)."""
    vid = youtube_id(url)
    if not vid:
        raise ValueError("Не похоже на ссылку YouTube")
    info = {"id": vid, "title": "", "author": "", "text": "", "seconds": 0.0, "wpm": 0}
    try:
        q = urllib.parse.quote(f"https://www.youtube.com/watch?v={vid}", safe="")
        with urllib.request.urlopen(f"{OEMBED}?url={q}&format=json", timeout=20) as r:
            j = json.loads(r.read().decode("utf-8"))
        info["title"], info["author"] = j.get("title", ""), j.get("author_name", "")
    except Exception:
        pass
    try:
        text, dur = get_transcript(vid)
        info["seconds"] = dur
        info["wpm"] = int(len(text.split()) / (dur / 60)) if dur > 30 else 0
        info["text"] = text[:12000]
    except Exception as e:
        info["error"] = str(e)[:160]
    if not info["title"] and not info["text"]:
        raise RuntimeError("Не удалось получить данные видео. Проверьте ссылку и интернет, "
                           "или вставьте текст видео вручную в поле истории.")
    return info


def reference_brief(api_key, ref, lang_name, tone=""):
    """Разбор образца: что цепляет зрителя, и ТЗ на новое оригинальное видео."""
    src = (f"Title: {ref.get('title', '')}\nChannel: {ref.get('author', '')}\n"
           f"Transcript:\n{ref.get('text') or '(not available, judge by the title only)'}")
    extra = f" Genre and tone guidance: {tone}" if tone else ""
    txt = claude_text(
        api_key,
        "You are a story analyst for YouTube. Never copy. Return ONLY JSON.",
        "Study this reference video. Identify why it holds attention: topic, hook technique, "
        "structure and pacing. Then write a BRIEF (170-230 words) for a NEW, fully ORIGINAL video "
        "that uses the same kind of appeal: new characters and names, a different setting and "
        "different plot events, all in fresh wording. Do not reuse sentences, names, jokes or "
        "distinctive scenes from the reference. Start the brief with 'Why it works:' (2 lines), "
        "then 'Brief:'. Also judge the editing rhythm of the reference: 'dynamic' (a new shot "
        f"every few seconds) or 'calm'. The audience speaks {lang_name}.{extra}\n"
        'JSON: {"brief": str, "pace": "dynamic or calm"}\n\n' + src, 2000, "разбор образца")
    try:
        d = parse_json_text(txt)
        return {"brief": str(d.get("brief", "")).strip() or txt,
                "pace": d.get("pace") if d.get("pace") in ("calm", "dynamic") else ""}
    except Exception:
        return {"brief": txt, "pace": ""}


def claude_vision(api_key, system, user, images, max_tokens=800, what="рисовка"):
    client = anthropic.Anthropic(api_key=api_key)
    blocks = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                           "data": base64.b64encode(b).decode()}} for b in images]
    blocks.append({"type": "text", "text": user})
    msg = client.messages.create(model=CLAUDE_MODEL, max_tokens=max_tokens, system=system,
                                 messages=[{"role": "user", "content": blocks}])
    try:
        u = msg.usage
        spend(u.input_tokens * CLAUDE_IN_PER_TOKEN + u.output_tokens * CLAUDE_OUT_PER_TOKEN, what)
    except Exception:
        spend(0.03, what)
    return "".join(b.text for b in msg.content if b.type == "text").strip()


THUMB_URLS = ["https://img.youtube.com/vi/{id}/maxresdefault.jpg",
              "https://img.youtube.com/vi/{id}/hq1.jpg", "https://img.youtube.com/vi/{id}/hq2.jpg",
              "https://img.youtube.com/vi/{id}/hq3.jpg"]


def fetch_thumbs(vid):
    """Кадры-превью видео (отдаёт сам YouTube) для разбора рисовки."""
    out = []
    for u in THUMB_URLS:
        try:
            with urllib.request.urlopen(u.format(id=vid), timeout=20) as r:
                b = r.read()
            if len(b) > 3000:
                out.append(b)
        except Exception:
            continue
    if not out:
        try:
            with urllib.request.urlopen(f"https://img.youtube.com/vi/{vid}/hqdefault.jpg",
                                        timeout=20) as r:
                out.append(r.read())
        except Exception:
            pass
    return out


def reference_style(api_key, vid):
    """Описание рисовки образца как промпт стиля. Герои, логотипы и бренды не переносятся."""
    imgs = fetch_thumbs(vid)
    if not imgs:
        raise RuntimeError("Не удалось получить кадры видео")
    return claude_vision(
        api_key, "You are an art director. Reply with plain English text only.",
        "These are frames of a reference video. Describe ONLY its visual art style so that a "
        "different artist could create new, original images in the same style: medium and "
        "technique (e.g. flat vector, watercolor, 3D render, photo), line quality, color palette, "
        "lighting, texture, level of detail, framing and general character design language "
        "(proportions, simplification) in generic terms. Do NOT name the channel, any "
        "character, brand, logo or text, and do not describe a specific character's identity. "
        "40-70 words, one paragraph, directly usable as an image-generation style prompt.",
        imgs)


WPM = {"ru": 140, "en": 150, "es": 160, "de": 135, "fr": 155, "pt": 155}


def plan_frames(minutes, pace="calm", lang_code="en", wpm=None):
    """Сколько кадров и слов нужно на видео нужной длины."""
    sec = max(float(minutes), 0.5) * 60
    per = {"dynamic": 4.5, "action": 2.5}.get(pace, 14.0)
    cap = MAX_FRAMES_DYNAMIC if pace in ("dynamic", "action") else 60
    n = max(3, min(int(round(sec / per)), cap))
    words = int(minutes * (wpm or WPM.get(lang_code, 150)))
    return {"frames": n, "words": words, "sec_per_frame": sec / n,
            "capped": round(sec / per) > cap}


# ================================================================ шаблоны
TEMPLATE_KEYS = {"name": str, "description": str, "style": str, "tone": str, "lang": str,
                 "scenes": int, "look": str, "grain": bool, "vignette": bool, "sfx_on": bool,
                 "music": str, "sub_style": str, "sub_color": str, "vertical": bool,
                 "topic": str, "style_text": str}
TEMPLATES = {
    "Криминал: true crime": {
        "description": "Расследование маленького города: напряжённо, холодные тона, шёпот на кульминации.",
        "style": "Кино", "look": "cinema", "grain": True, "vignette": True, "sfx_on": True,
        "music": "Тревога", "scenes": 16, "lang": "Английский (США)",
        "tone": "True-crime documentary. Slow-burn suspense, factual-sounding narration, short "
                "punchy sentences, a shocking reveal around 70% of the story, cold ending. "
                "Use whisper and tense moods at the key moments.",
        "topic": IDEAS["Криминал"]},
    "Мистика и хоррор": {
        "description": "Жуткая история с лёгким безумием: ночь, тишина, нарастающий страх.",
        "style": "Тёмная графика", "look": "cold", "grain": True, "vignette": True, "sfx_on": True,
        "music": "Тайна", "scenes": 14, "lang": "Английский (США)",
        "tone": "Creepypasta / supernatural horror. Subtle dread over gore, unreliable details, "
                "an ending that leaves one unanswered question. Use night, wind, creak and "
                "heartbeat sounds.",
        "topic": IDEAS["Мистика"]},
    "Выживание": {
        "description": "Люди против стихии: холод, голод, решения на грани.",
        "style": "Реализм", "look": "cold", "grain": False, "vignette": True, "sfx_on": True,
        "music": "Эпика", "scenes": 16, "lang": "Английский (США)",
        "tone": "Survival drama. Concrete physical detail, escalating stakes, one moral choice, "
                "emotional hopeful ending.",
        "topic": IDEAS["Выживание"]},
    "История мира": {
        "description": "Малоизвестный поворот истории глазами простого человека.",
        "style": "Реализм", "look": "vintage", "grain": True, "vignette": True, "sfx_on": True,
        "music": "Эпика", "scenes": 18, "lang": "Английский (США)",
        "tone": "Narrative history. Vivid sensory detail, accurate and cautious with facts, "
                "a human witness, a surprising consequence at the end.",
        "topic": IDEAS["История"]},
    "Мотивация": {
        "description": "Путь со дна: тёплые кадры, сильные фразы, вертикальный формат для Shorts.",
        "style": "Кино", "look": "warm", "grain": False, "vignette": False, "sfx_on": False,
        "music": "Эпика", "scenes": 10, "lang": "Английский (США)", "vertical": True,
        "tone": "Motivational story. Raw low point, turning point, discipline montage, a few "
                "short powerful quotes, a triumphant end. Use epic and calm moods.",
        "topic": IDEAS["Мотивация"]},
    "Детская сказка": {
        "description": "Добрая сказка для малышей: яркие кадры, мягкий голос, без страшного.",
        "style": "Мультфильм 3D", "look": "warm", "grain": False, "vignette": False,
        "sfx_on": True, "music": "Спокойствие", "scenes": 12, "lang": "Английский (США)",
        "tone": "Gentle bedtime fairy tale for children aged 3-7. Simple words, friendly animal "
                "or child heroes, repetition, a kind lesson, no scary content. Use calm mood.",
        "topic": "A little fox who is afraid of the dark meets a firefly and learns that small "
                 "lights can guide anyone home."},
    "Тачки и ночной город": {
        "description": "Неон, ночные гонки, динамичные панорамы.",
        "style": "Кино", "look": "cinema", "grain": False, "vignette": True, "sfx_on": True,
        "music": "Тревога", "scenes": 12, "lang": "Английский (США)",
        "tone": "Neon-noir car thriller. Fast, stylish, short sentences, one mysterious rival car "
                "that looks identical in every scene.",
        "topic": IDEAS["Тачки"]},
    "Удивительные факты": {
        "description": "Подборка фактов с хуком: быстро, ярко, для Shorts.",
        "style": "Комикс", "look": "", "grain": False, "vignette": False, "sfx_on": False,
        "music": "Спокойствие", "scenes": 10, "lang": "Английский (США)", "vertical": True,
        "tone": "Fast 'did you know' fact video. Each scene is one surprising, verifiable fact "
                "with a punchy opener and a payoff; open with the most shocking fact; use "
                "excited mood.",
        "topic": "10 mind-blowing facts about the deep ocean that sound fake but are true."},
}
TEMPLATE_DIR_NAME = "templates"


def sanitize_template(d):
    if not isinstance(d, dict) or not str(d.get("name", "")).strip():
        raise ValueError("Это не файл шаблона")
    out = {}
    for k, typ in TEMPLATE_KEYS.items():
        v = d.get(k)
        if v is None:
            continue
        if typ is bool:
            out[k] = bool(v)
        elif typ is int:
            try:
                out[k] = max(3, min(int(v), 60))
            except (TypeError, ValueError):
                pass
        else:
            out[k] = str(v)[:2500 if k in ("tone", "topic") else 200]
    out["name"] = out["name"].strip()
    return out


def user_templates():
    out = {}
    d = OUT_ROOT / TEMPLATE_DIR_NAME
    for f in sorted(d.glob("*.nbstpl")) if d.exists() else []:
        try:
            t = sanitize_template(json.loads(f.read_text(encoding="utf-8")))
            out[t["name"]] = t
        except Exception:
            continue
    return out


def all_templates():
    t = {k: dict(v, name=k) for k, v in TEMPLATES.items()}
    t.update(user_templates())
    return t


def save_template_file(path, tpl):
    t = sanitize_template(tpl)
    Path(path).write_text(json.dumps(t, ensure_ascii=False, indent=2), encoding="utf-8")
    return t


def install_template(tpl):
    """Кладёт шаблон в папку пользовательских шаблонов (в каталоге он появится сам)."""
    t = sanitize_template(tpl)
    d = OUT_ROOT / TEMPLATE_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w\- ]+", "", t["name"], flags=re.U).strip() or "template"
    (d / f"{safe}.nbstpl").write_text(json.dumps(t, ensure_ascii=False, indent=2), encoding="utf-8")
    return t


# ================================================================ набор виджетов
BG = "#111113"
SURFACE = "#141417"
CARD = "#18181C"
FIELD = "#1F1F24"
BORDER = "#2C2C33"
LINE = "#3A3220"
TEXT = "#EDEDEF"
MUTED = "#9A9AA3"
DIM = "#64646D"
ACCENT = "#E8B931"          # золото эмблемы
ACCENT_H = "#FFD45C"
ACCENT_D = "#A8831C"
ACCENT_BG = "#2A2414"
GOLD_TXT = "#F5D77E"
ON_ACCENT = "#111113"
GOOD = "#34D399"
BAD = "#FF6B6B"
WARN = "#F59E0B"

# ================================================================ ИНФО-ВИДЕО: движок
# Плоская 2D-инфографика в стиле «выживание»: тёмный фон, схемы, безликие герои, крупные подписи.
# Всё рисуется кодом (Pillow), картинки OpenAI не нужны. Кадры уходят в FFmpeg.
SS = 2  # сглаживание: рисуем в 2 раза крупнее и уменьшаем

INFO_THEMES = {
    "night": dict(bg="#0b1020", bg2="#16203a", panel="#1b2542", line="#c9d1e6", dim="#5c6a8e",
                  gold="#f2b632", red="#e0503f", blue="#4a86d6", green="#47b878", paper="#efe3c4",
                  ink="#1b2a52", skin="#d9a77b", orange="#e08a2c"),
    "ember": dict(bg="#140a0a", bg2="#2a1414", panel="#2a1a1a", line="#e6cfc9", dim="#8e5c5c",
                  gold="#f2a032", red="#e8402f", blue="#6a8ac0", green="#6fb87a", paper="#ecdcc0",
                  ink="#3a1b1b", skin="#d9a77b", orange="#e8742c"),
    "ice": dict(bg="#0a1418", bg2="#14282f", panel="#173038", line="#d2e6ea", dim="#5c8a94",
                gold="#f2d04a", red="#e0603f", blue="#58b4d6", green="#47c8a0", paper="#e8eee6",
                ink="#173038", skin="#d9a77b", orange="#e09a3c"),
}
INFO_TYPES = ("building", "plan", "list", "counter", "cards", "scene", "chart", "dots", "text", "outro",
              "objects", "custom", "rule", "gauge", "houses", "phone", "poster", "choice", "map", "bar", "closeup", "facade", "art")
INFO_TYPE_NAMES = {"building": "Разрез дома по этажам", "plan": "План помещения", "list": "Список на бумаге",
                   "counter": "Большое число / таймер", "cards": "Карточки сравнения",
                   "scene": "Герой в сцене", "chart": "График", "dots": "Счётчик шагов",
                   "text": "Крупный текст", "outro": "Финальная заставка",
                   "objects": "Предметы по словам", "custom": "Рисунок ИИ (любой)",
                   "rule": "Карточка правила", "gauge": "Шкала со стрелкой", "houses": "Ряд домов с огнями",
                   "phone": "Экран телефона", "poster": "Лист «разыскивается»", "choice": "Выбор героя",
                   "map": "Карта с маршрутом", "bar": "Полоса значения", "closeup": "Крупный план лица",
                   "facade": "Фасад дома с окнами", "art": "ИИ-картинка на весь кадр"}
INFO_SETTINGS = {"door": "Дверь", "corridor": "Коридор", "window": "Окно, палатка", "stairs": "Лестница",
                 "city": "Город на закате", "truck": "Грузовик", "room": "Комната", "road": "Дорога"}

# ================================================================ СТИЛИ РИСОВКИ, ПЕРСОНАЖИ, НОВЫЕ СЦЕНЫ
INFO_STYLES = {
    "flat": dict(name="Плоский 2D с лицами", theme="flat", mode="flat", fig="face",
                 note="Милые герои с лицами, как в популярных видео-историях"),
    "stick": dict(name="Стикман (светлый)", theme="paper", mode="outline", fig="stick",
                  note="Чёрные линии на светлом фоне, классика объясняющих видео"),
    "stickdark": dict(name="Стикман (тёмный)", theme="ink", mode="outline", fig="stick",
                      note="Светлые линии на тёмном фоне"),
    "chalk": dict(name="Мел на доске", theme="chalk", mode="outline", fig="stick",
                  note="Меловые линии на зелёной доске"),
    "comic": dict(name="Комикс", theme="comic", mode="comic", fig="face",
                  note="Яркие цвета и толстые чёрные контуры"),
    "noir": dict(name="Нуар (чёрно-белый с красным)", theme="noir", mode="flat", fig="face", gray=True,
                 note="Серые герои и локации, только красные акценты"),
    "warm": dict(name="Тёплый (дача, ферма)", theme="warm", mode="flat", fig="face",
                 note="Коричневые и жёлтые тона, уютные локации"),
    "night": dict(name="Инфографика (ночь)", theme="night", mode="flat", fig="block",
                  note="Тёмные схемы, безликие герои"),
}
INFO_THEMES.update({
    "noir": dict(bg="#0a0a0c", bg2="#1a1a1e", panel="#202024", line="#d8d8d8", dim="#6a6a70", gold="#e6e6e6",
                 red="#e0362c", blue="#9aa0aa", green="#8a9a8a", paper="#cfcfcf", ink="#101010", skin="#b9b9b9",
                 orange="#d8d8d8"),
    "warm": dict(bg="#2e2118", bg2="#4a3524", panel="#5a4129", line="#f1e6c9", dim="#a58a66", gold="#f3b52e",
                 red="#e5483b", blue="#6fa8dc", green="#6a9a5a", paper="#f1e6c9", ink="#2a1b10", skin="#f3e0c9",
                 orange="#e8892f"),
    "flat": dict(bg="#18222f", bg2="#27384b", panel="#22344a", line="#d6dee8", dim="#6a7f96", gold="#f3b52e",
                 red="#e5483b", blue="#4a8fe0", green="#2f9e5e", paper="#f1e6c9", ink="#1b2a52", skin="#f3e6d7",
                 orange="#e8892f"),
    "paper": dict(bg="#f3efe6", bg2="#fffdf8", panel="#ffffff", line="#1b1b1f", dim="#8a867c", gold="#e5a417",
                  red="#d93a2e", blue="#2f6fd6", green="#2d9d5a", paper="#ffffff", ink="#1b1b1f", skin="#ffffff",
                  orange="#e8742c"),
    "ink": dict(bg="#0f1219", bg2="#1a2030", panel="#161b27", line="#eef1f6", dim="#6b7488", gold="#f2c14b",
                red="#ef5a4a", blue="#5aa2f2", green="#52c284", paper="#eef1f6", ink="#0f1219", skin="#0f1219",
                orange="#f19a3e"),
    "chalk": dict(bg="#1d3a30", bg2="#2a4d3f", panel="#24463a", line="#f1efe4", dim="#7fa392", gold="#f3d36b",
                  red="#ff8a78", blue="#8cc7ff", green="#a4e8ae", paper="#f1efe4", ink="#1d3a30", skin="#1d3a30",
                  orange="#ffb067"),
    "comic": dict(bg="#ffd23f", bg2="#ffe88a", panel="#fff7df", line="#111111", dim="#8a6d00", gold="#ff9f1c",
                  red="#e63946", blue="#3a86ff", green="#2ec4b6", paper="#fff7df", ink="#111111", skin="#ffe0c2",
                  orange="#ff7f11"),
})
INFO_SETTINGS.update({"store": "Магазин", "aisle": "Проход между полками", "street": "Ночная улица",
                      "parking": "Парковка сверху", "forest": "Лес ночью", "roof": "Крыша", "basement": "Подвал",
                      "bedroom": "Спальня ночью", "hallway": "Тёмный коридор с дверями", "metro": "Тоннель метро",
                      "farm": "Ферма и поле", "bunker": "Убежище (гермодверь)", "crane": "Башенный кран"})
INFO_POSES = {"idle": "стоит", "talk": "говорит", "walk": "идёт", "run": "бежит", "wave": "машет",
              "point": "показывает", "scared": "боится"}
ACCENT_NAMES = ("gold", "red", "blue", "green", "orange")


def theme_for(style, palette="night"):
    st = INFO_STYLES.get(style) or INFO_STYLES["night"]
    name = palette if style in (None, "night") and palette in INFO_THEMES else st["theme"]
    T = dict(INFO_THEMES[name])
    T["mode"], T["fig"], T["style"] = st["mode"], st["fig"], style or "night"
    T["gray"] = bool(st.get("gray"))
    return T


def _is_dark(hexc):
    c = _hex(hexc)
    return (c[0] * 0.3 + c[1] * 0.59 + c[2] * 0.11) < 110


def _style_shape(s, T, fill, line):
    """Подгоняет цвета фигуры под стиль: контуры для стикманов и мела, толстый контур для комикса."""
    mode = T.get("mode", "flat")
    if mode == "flat":
        return fill, line, None
    ink = T["line"]
    if str(s.get("c", "")).startswith("#") and len(str(s.get("c", ""))) == 9:
        return (fill, None, None) if mode == "comic" else (None, None, None)
    if mode == "comic":
        return fill, (line or ("#111111" if fill else None)), 3.0
    # outline: цветные акценты остаются, всё остальное прозрачное с контуром
    cname = str(s.get("c", ""))
    accent = cname in ACCENT_NAMES or (cname.startswith("#") and len(cname) == 7 and cname.lower() not in ("#ffffff", "#000000")
                                       and max(_hex(cname)[:3]) - min(_hex(cname)[:3]) > 90)
    if fill is None:
        return None, line or ink, None
    if accent:
        return fill, ink, 3.0
    return T["bg2"] if not _is_dark(T["bg2"]) else T["bg"], ink, 3.0



_IFONTS = {}


def info_font(size, heavy=True):
    size = max(8, int(size))
    key = (size, heavy)
    if key in _IFONTS:
        return _IFONTS[key]
    names = (("ariblk.ttf", "Arial Black.ttf", "/System/Library/Fonts/Supplemental/Arial Black.ttf",
              "arialbd.ttf", "Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
              "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf") if heavy else
             ("arialbd.ttf", "Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
              "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"))
    f = None
    for n in names:
        try:
            f = ImageFont.truetype(n, size)
            break
        except Exception:
            continue
    if f is None:
        f = ImageFont.load_default(size)
    _IFONTS[key] = f
    return f


def _hex(c, a=255):
    c = c.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), a)


def _mix(c1, c2, k):
    a, b = _hex(c1), _hex(c2)
    return "#%02x%02x%02x" % tuple(int(a[i] * (1 - k) + b[i] * k) for i in range(3))


class Pen:
    """Рисование со сглаживанием. Координаты в обычных пикселях, холст в SS раз крупнее."""

    def __init__(self, w, h):
        self.w, self.h = int(w), int(h)
        self.im = Image.new("RGBA", (self.w * SS, self.h * SS), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)

    def rr(self, box, r, fill=None, outline=None, w=0):
        x0, y0, x1, y1 = [v * SS for v in box]
        self.d.rounded_rectangle((x0, y0, x1, y1), radius=max(0, r * SS), fill=fill, outline=outline,
                                 width=int(w * SS))

    def el(self, box, fill=None, outline=None, w=0):
        self.d.ellipse([v * SS for v in box], fill=fill, outline=outline, width=int(w * SS))

    def ln(self, pts, fill, w):
        pts = [(x * SS, y * SS) for x, y in pts]
        self.d.line(pts, fill=fill, width=max(1, int(w * SS)), joint="curve")
        r = w * SS / 2
        for x, y in (pts[0], pts[-1]):
            self.d.ellipse((x - r, y - r, x + r, y + r), fill=fill)

    def pg(self, pts, fill):
        self.d.polygon([(x * SS, y * SS) for x, y in pts], fill=fill)

    def tx(self, xy, text, size, fill, anchor="la", stroke=0, sfill=None, heavy=True):
        self.d.text((xy[0] * SS, xy[1] * SS), text, font=info_font(size * SS, heavy), fill=fill,
                    anchor=anchor, stroke_width=int(stroke * SS), stroke_fill=sfill)

    def done(self):
        return self.im.resize((self.w, self.h), Image.LANCZOS)


def text_w(text, size, heavy=True):
    return info_font(size, heavy).getlength(text)


def wrap_lines(text, size, maxw, heavy=True, max_lines=4):
    words, lines, cur = str(text).split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if text_w(t, size, heavy) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines[:max_lines]


class Sprite:
    def __init__(self, img, x, y, t0=0.0, anim="fade", dur=0.4, pulse=False, dyn=None, w=None, h=None):
        self.img, self.x, self.y, self.t0, self.anim, self.dur = img, int(x), int(y), t0, anim, dur
        self.pulse, self.dyn = pulse, dyn
        self.path, self.fl = None, 0


# ---------------------------------------------------------------- фигуры героев
_FIG = {}
ROLE_WORDS = (("old", ("old", "elder", "старик", "дед", "стар", "комендант", "инженер", "сосед", "мужчина")),
              ("kid", ("kid", "child", "ребён", "ребен", "дев", "мальч", "лиза", "дочь", "сын")),
              ("woman", ("woman", "girl", "женщ", "жена", "мама", "соседка")),
              ("dark", ("dark", "тень", "силуэт", "shadow", "враг", "чужой", "мародёр"))
              )


CAST = {}          # имя героя (строчными) -> описание; наполняется register_cast


def role_of(text):
    t = str(text).lower()
    for nm in CAST:
        if nm and nm in t:
            return nm
    for r, ws in ROLE_WORDS:
        if any(w in t for w in ws):
            return r
    return "hero"


def fig_sprite(h, role="hero", T=None):
    key = (int(h), role)
    if key in _FIG:
        return _FIG[key]
    T = T or INFO_THEMES["night"]
    role = role if role in ("hero", "old", "kid", "woman", "dark") else "hero"
    kid = role == "kid"
    hh = int(h * (0.62 if kid else 1))
    w = int(hh * 0.56)
    p = Pen(w, hh)
    skin = T["skin"]
    col = {"hero": ("#2e3f66", "#1c2540", "#15151c", "#7b6540"),
           "old": ("#667a3f", "#3a4130", "#c8c8c8", None),
           "kid": ("#c2463d", "#2a2f55", "#3a2418", None),
           "woman": ("#7b55a8", "#2a2f55", "#4a2f1e", None),
           "dark": ("#06080e", "#06080e", "#06080e", None)}.get(role) or ("#2e3f66", "#1c2540", "#15151c", "#7b6540")
    jacket, pants, hair, pack = col
    skin = "#06080e" if role == "dark" else skin
    cx = w / 2
    hr = hh * 0.105
    p.rr((cx - hh * 0.095, hh * 0.64, cx - hh * 0.005, hh * 0.985), hh * 0.03, fill=pants)
    p.rr((cx + hh * 0.005, hh * 0.64, cx + hh * 0.095, hh * 0.985), hh * 0.03, fill=pants)
    if pack:
        p.rr((cx - hh * 0.2, hh * 0.27, cx + hh * 0.2, hh * 0.58), hh * 0.05, fill=pack)
    p.rr((cx - hh * 0.17, hh * 0.24, cx + hh * 0.17, hh * 0.66), hh * 0.07, fill=jacket)
    p.rr((cx - hh * 0.235, hh * 0.26, cx - hh * 0.16, hh * 0.56), hh * 0.035, fill=_mix(jacket, "#000000", 0.2))
    p.rr((cx + hh * 0.16, hh * 0.26, cx + hh * 0.235, hh * 0.56), hh * 0.035, fill=_mix(jacket, "#000000", 0.2))
    p.rr((cx - hh * 0.03, hh * 0.19, cx + hh * 0.03, hh * 0.26), 2, fill=skin)
    p.el((cx - hr, hh * 0.085, cx + hr, hh * 0.085 + hr * 2), fill=skin)
    p.d.pieslice([(cx - hr * 1.05) * SS, (hh * 0.075) * SS, (cx + hr * 1.05) * SS, (hh * 0.075 + hr * 2.1) * SS],
                 180, 360, fill=hair)
    if role == "woman":
        p.rr((cx - hr * 1.1, hh * 0.1, cx - hr * 0.7, hh * 0.3), 4, fill=hair)
        p.rr((cx + hr * 0.7, hh * 0.1, cx + hr * 1.1, hh * 0.3), 4, fill=hair)
    img = p.done()
    _FIG[key] = img
    return img


# ---------------------------------------------------------------- фон, ярлык, подписи
def make_bg(W, H, T):
    base = Image.new("RGB", (W, H), T["bg"])
    g = Image.radial_gradient("L").resize((W, H), Image.BILINEAR)       # 0 в центре, 255 на краях
    g = ImageOps.invert(g).point(lambda v: int(v * 0.55))
    light = Image.new("RGB", (W, H), T["bg2"])
    base = Image.composite(light, base, g)
    d = ImageDraw.Draw(base)
    rnd = hashlib.md5(T["bg"].encode()).digest()
    for i in range(0, 14):
        x = (rnd[i] * 97 + i * 211) % W
        y = (rnd[(i * 3) % 16] * 131 + i * 389) % H
        d.ellipse((x, y, x + 2, y + 2), fill=_mix(T["bg2"], T["line"], 0.25))
    if T.get("style") == "night" or T.get("theme") == "night":
        r_ = int(W * 0.034)
        mx, my = int(W * 0.84), int(H * 0.075)
        d.ellipse((mx - r_ * 2, my - r_ * 2, mx + r_ * 2, my + r_ * 2), fill=_mix(T["bg"], "#8a8470", 0.07))
        d.ellipse((mx - r_, my - r_, mx + r_, my + r_), fill="#8f8a78")
        d.ellipse((mx - r_ * 0.4, my - r_ * 0.5, mx + r_ * 0.1, my), fill="#7d7968")
    if T.get("mode") == "comic":
        step = max(14, W // 34)
        dc = _mix(T["bg"], "#000000", 0.1)
        for gy in range(0, H, step):
            for gx in range(0, W, step):
                ox_ = step // 2 if (gy // step) % 2 else 0
                d.ellipse((gx + ox_, gy, gx + ox_ + step // 4, gy + step // 4), fill=dc)
    return base


def tag_sprite(text, W, H, U, T):
    size = 30 * U
    tw_ = text_w(text, size)
    w, h = int(tw_ + 60 * U), int(64 * U)
    pad = int(12 * U)
    p = Pen(w + pad * 2, h + pad * 2)
    p.rr((pad + 3 * U, pad + 4 * U, pad + w + 3 * U, pad + h + 4 * U), 3, fill=(0, 0, 0, 90))
    p.rr((pad, pad, pad + w, pad + h), 3, fill=T["paper"])
    m = re.match(r"^(\d+[.)]?)\s*(.*)$", text)
    if m and m.group(2):
        nx = text_w(m.group(1) + " ", size)
        p.tx((pad + 28 * U, pad + h / 2), m.group(1), size, T["red"], "lm")
        p.tx((pad + 28 * U + nx, pad + h / 2), m.group(2), size, "#14161d", "lm")
    else:
        p.tx((pad + w / 2, pad + h / 2), text, size, "#14161d", "mm")
    img = p.done().rotate(-1.6, resample=Image.BICUBIC, expand=True)
    return img


CAP_SQ = 0.84   # сжатие по ширине: буквы получаются узкими и высокими, как в популярных видео


def cap_colors(T):
    light = T.get("mode") == "outline" and not _is_dark(T["bg"])
    if light:
        return "#111111", "#ffffff", T["red"], T["blue"]
    return "#ffffff", "#05070c", T["gold"], T["red"]


def caption_sprite(words, hl, W, H, U, T, red=None):
    """Блок субтитров: узкие жирные буквы, ключевые слова золотом, слова с «!» красным."""
    fill0, stroke0, c_hl, c_red = cap_colors(T)
    red = red or set()
    size = 64 * U
    maxw = W * 0.9 / CAP_SQ
    for _ in range(9):
        lines, cur = [], []
        for w_ in words:
            test = " ".join(cur + [w_])
            if text_w(test.upper(), size) <= maxw or not cur:
                cur.append(w_)
            else:
                lines.append(cur)
                cur = [w_]
        lines.append(cur)
        if len(lines) <= 2 and all(text_w(" ".join(l).upper(), size) <= maxw for l in lines):
            break
        size *= 0.92
    lh = int(size * 1.16)
    pw, ph = int(W / CAP_SQ), lh * len(lines) + int(24 * U)
    p = Pen(pw, ph)
    st = max(3, size * 0.11)
    for i, line in enumerate(lines):
        txt = " ".join(line).upper()
        x = (pw - text_w(txt, size)) / 2
        y = int(12 * U) + i * lh
        for wd in line:
            w_u = wd.upper()
            key = re.sub(r"[^\wа-яё]", "", wd.lower())
            col = c_red if key in red else (c_hl if (key in hl or re.search(r"\d", wd)) else fill0)
            p.tx((x, y), w_u, size, col, "la", stroke=st, sfill=stroke0)
            x += text_w(w_u + " ", size)
    return p.done().resize((int(W), ph), Image.LANCZOS)


def caption_karaoke(words, hl, W, U, T, red=None):
    """Субтитры-караоке: возвращает картинки для 1..n сказанных слов. Ещё не сказанные слова тусклые."""
    fill0, stroke0, c_hl, c_red = cap_colors(T)
    red = red or set()
    dim = _mix(T["bg"], fill0, 0.42)
    size = 64 * U
    maxw = W * 0.9 / CAP_SQ
    for _ in range(9):
        lines, cur = [], []
        for i_, w_ in enumerate(words):
            test = " ".join(x for _, x in cur + [(i_, w_)])
            if text_w(test.upper(), size) <= maxw or not cur:
                cur.append((i_, w_))
            else:
                lines.append(cur)
                cur = [(i_, w_)]
        lines.append(cur)
        if len(lines) <= 2 and all(text_w(" ".join(x for _, x in l).upper(), size) <= maxw for l in lines):
            break
        size *= 0.92
    lh = int(size * 1.16)
    pw, ph = int(W / CAP_SQ), lh * len(lines) + int(24 * U)
    st = max(3, size * 0.11)
    imgs = []
    for k in range(1, len(words) + 1):
        p = Pen(pw, ph)
        for li, line in enumerate(lines):
            txt = " ".join(x for _, x in line).upper()
            x = (pw - text_w(txt, size)) / 2
            y = int(12 * U) + li * lh
            for i_, wd in line:
                w_u = wd.upper()
                key = re.sub(r"[^\wа-яё]", "", wd.lower())
                if i_ < k:
                    col = c_red if key in red else (c_hl if (key in hl or re.search(r"\d", wd)) else fill0)
                    p.tx((x, y), w_u, size, col, "la", stroke=st, sfill=stroke0)
                else:
                    p.tx((x, y), w_u, size, dim, "la")
                x += text_w(w_u + " ", size)
        imgs.append(p.done().resize((int(W), ph), Image.LANCZOS))
    return imgs


def word_times(words, t0, t1):
    """Когда звучит каждое слово блока: время делится по длине слов."""
    wt = [len(re.sub(r"\W", "", w_)) + 1.5 for w_ in words]
    tot, t, out = sum(wt), t0, []
    for w_ in wt:
        out.append(t)
        t += (t1 - t0) * w_ / tot
    return out


def caption_chunks(text, hl_words, dur, max_words=3):
    """Делит текст на блоки по 2-3 слова и раздаёт им время пропорционально длине слов."""
    words = text.split()
    if not words:
        return []
    chunks, cur = [], []
    for w_ in words:
        cur.append(w_)
        end = bool(re.search(r"[.!?…,;:—]$", w_))
        if len(cur) >= max_words or (end and len(cur) >= 2):
            chunks.append(cur)
            cur = []
    if cur:
        if chunks and len(cur) == 1 and len(chunks[-1]) < max_words:
            chunks[-1] += cur
        else:
            chunks.append(cur)
    weights = [sum(len(w_) + 2 for w_ in c) for c in chunks]
    tot, t, out = float(sum(weights)), 0.0, []
    span = max(0.5, dur - 0.35)
    for c, wt in zip(chunks, weights):
        d = span * wt / tot
        out.append((t, t + d, c))
        t += d
    return out


# ---------------------------------------------------------------- визуалы
def _reveal(n, dur, first=0.35):
    step = max(0.3, min(1.1, (dur * 0.75) / max(n, 1)))
    return [first + i * step for i in range(n)]


def _num(s, default=None):
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(s))
    return float(m.group(0).replace(",", ".")) if m else default


def vis_building(box, v, dur, U, T):
    bx, by, bw, bh = box
    items = [str(x) for x in v.get("items", [])][:6]
    marks = []
    for it in items:
        n_ = _num(it)
        if n_ is not None:
            lab = re.sub(r"^\s*-?\d+(?:[.,]\d+)?\s*[:\-–.)]?\s*(этаж\w*|эт\.?|floor)?\s*[:\-–]?\s*", "", it, flags=re.I)
            marks.append((int(n_), lab.strip()))
    rng = re.findall(r"\d+", str(v.get("value", "")))
    if len(rng) >= 2:
        lo, hi = sorted((int(rng[0]), int(rng[1])))
    elif marks:
        lo, hi = min(m[0] for m in marks) - 2, max(m[0] for m in marks) + 2
    else:
        lo, hi = 1, 12
    if hi - lo > 19:
        lo = hi - 19
    n = hi - lo + 1
    tw_, th_ = int(bw * 0.56), int(bh * 0.94)
    tx0, ty0 = bx + int(bw * 0.12), by + int(bh * 0.03)
    fh = th_ / n
    sp = []
    p = Pen(tw_ + int(70 * U), th_ + 6)
    p.rr((int(46 * U), 2, int(46 * U) + tw_, 2 + th_), 8, fill=T["panel"], outline=T["line"], w=3 * U)
    for i in range(n):
        y = 2 + i * fh
        if i:
            p.ln([(int(46 * U), y), (int(46 * U) + tw_, y)], _mix(T["panel"], T["line"], 0.35), 1.5 * U)
        fl = hi - i
        p.tx((int(38 * U), y + fh / 2), str(fl), max(11, min(20, fh * 0.5)) * U, T["dim"], "rm", heavy=False)
    sp.append(Sprite(p.done(), tx0 - int(46 * U), ty0, 0.0, "fade", 0.5))
    times = _reveal(len(marks), dur)
    for k, (fl, lab) in enumerate(marks):
        if not (lo <= fl <= hi):
            continue
        yc = ty0 + 2 + (hi - fl) * fh + fh / 2
        hero = k == 0
        col = T["gold"] if hero else T["red"]
        band = Pen(tw_, int(fh))
        band.rr((0, 0, tw_, fh), 4, fill=_hex(col, 70))
        sp.append(Sprite(band.done(), tx0, int(yc - fh / 2), times[k], "fade", 0.5))
        fg = fig_sprite(fh * 1.9, "hero" if hero else role_of(lab), T)
        sp.append(Sprite(fg, tx0 + int(tw_ * (0.2 if hero else 0.55)), int(yc + fh / 2 - fg.height), times[k], "pop", 0.4))
        dot = Pen(int(22 * U), int(22 * U))
        dot.el((2, 2, 20 * U, 20 * U), fill=col)
        sp.append(Sprite(dot.done(), tx0 + tw_ + int(10 * U), int(yc - 10 * U), times[k], "pop", 0.35, pulse=not hero))
        if lab:
            lp = Pen(int(bw * 0.34), int(fh + 10))
            ls = wrap_lines(lab, 19 * U, bw * 0.30, True, 2)
            for j, l_ in enumerate(ls):
                lp.tx((2, fh / 2 + (j - (len(ls) - 1) / 2) * 24 * U), l_, 19 * U, col, "lm")
            sp.append(Sprite(lp.done(), tx0 + tw_ + int(40 * U), int(yc - fh / 2 - 4), times[k] + 0.1, "rise", 0.4))
    return sp


_ICON_WORDS = (("water", ("вод", "water", "бутыл")), ("candle", ("свеч", "candle", "фонар", "лампа")),
               ("tent", ("палат", "tent", "костёр", "костер")), ("bed", ("кроват", "bed", "диван", "матрас")),
               ("food", ("еда", "food", "консерв", "запас", "продукт")), ("key", ("ключ", "key")),
               ("tool", ("молот", "tool", "топор", "инструмент", "нож")))


def _icon(kind, s, T):
    p = Pen(int(s), int(s))
    if kind == "water":
        p.rr((s * 0.1, s * 0.28, s * 0.9, s * 0.72), s * 0.22, fill="#e6ebf5")
    elif kind == "candle":
        p.rr((s * 0.4, s * 0.45, s * 0.6, s * 0.95), 3, fill=T["paper"])
        p.pg([(s * 0.5, s * 0.1), (s * 0.62, s * 0.4), (s * 0.38, s * 0.4)], T["gold"])
    elif kind == "tent":
        p.pg([(s * 0.5, s * 0.1), (s * 0.95, s * 0.9), (s * 0.05, s * 0.9)], T["orange"])
    elif kind == "bed":
        p.rr((s * 0.05, s * 0.3, s * 0.95, s * 0.75), 5, fill="#6b4f3a")
    elif kind == "food":
        p.rr((s * 0.2, s * 0.15, s * 0.8, s * 0.85), 6, fill="#e4e8ef")
    elif kind == "key":
        p.el((s * 0.1, s * 0.3, s * 0.4, s * 0.6), outline=T["gold"], w=s * 0.08)
        p.rr((s * 0.38, s * 0.42, s * 0.92, s * 0.5), 2, fill=T["gold"])
    elif kind == "tool":
        p.rr((s * 0.46, s * 0.1, s * 0.56, s * 0.95), 3, fill="#8a8f9c")
        p.rr((s * 0.2, s * 0.1, s * 0.8, s * 0.28), 4, fill="#aab0bd")
    else:
        p.rr((s * 0.2, s * 0.2, s * 0.8, s * 0.8), 6, fill="#7c8296")
    return p.done()


def vis_plan(box, v, dur, U, T):
    bx, by, bw, bh = box
    rooms = []
    for it in v.get("items", [])[:4]:
        name, _, rest = str(it).partition(":")
        rooms.append((name.strip().upper(), [x.strip() for x in re.split(r"[,;]", rest) if x.strip()]))
    while len(rooms) < 2:
        rooms.append(("", []))
    fw, fh = int(bw * 0.94), int(min(bh * 0.74, bw * 0.78))
    fx, fy = bx + (bw - fw) // 2, by + int(bh * 0.04)
    layout = [(0, 0, .45, .5), (.45, 0, 1, .5), (0, .5, .6, 1), (.6, .5, 1, 1)]
    sp = []
    times = _reveal(len(rooms), dur)
    for k, (name, things) in enumerate(rooms):
        x0, y0, x1, y1 = layout[k]
        rx0, ry0, rx1, ry1 = int(fw * x0), int(fh * y0), int(fw * x1), int(fh * y1)
        rw, rh = rx1 - rx0, ry1 - ry0
        p = Pen(rw + 2, rh + 2)
        p.rr((1, 1, rw + 1, rh + 1), 2, fill=_hex(T["panel"], 230), outline=T["line"], w=3.5 * U)
        p.tx((14 * U, 12 * U), name, 17 * U, T["dim"], "la", heavy=False)
        sp.append(Sprite(p.done(), fx + rx0 - 1, fy + ry0 - 1, times[k], "fade", 0.45))
        n = len(things)
        isz = int(min(rw / max(n, 1) * 0.7, rh * 0.42, 76 * U))
        for j, th in enumerate(things[:4]):
            kind = "box"
            for kd, ws in _ICON_WORDS:
                if any(w_ in th.lower() for w_ in ws):
                    kind = kd
                    break
            ix = fx + rx0 + int((rw - n * isz * 1.25) / 2 + j * isz * 1.25 + isz * 0.12)
            iy = fy + ry0 + int(rh * 0.42)
            oi = object_img(th, isz, T, v.get("_icons"))
            sp.append(Sprite(oi if oi is not None else _icon(kind, isz, T), ix, iy, times[k] + 0.25 + j * 0.2, "pop", 0.35))
            tl = Pen(int(isz * 1.4), int(20 * U))
            tl.tx((isz * 0.7, 2), th[:14], 13 * U, T["line"], "ma", heavy=False)
            sp.append(Sprite(tl.done(), ix - int(isz * 0.2), iy + isz + 4, times[k] + 0.35 + j * 0.2, "fade", 0.3))
    return sp


def vis_list(box, v, dur, U, T):
    bx, by, bw, bh = box
    items = [str(x) for x in v.get("items", [])][:12]
    pw, ph = int(bw * 0.8), int(bh * 0.92)
    p = Pen(pw + 40, ph + 40)
    p.rr((26, 30, pw + 26, ph + 30), 6, fill=(0, 0, 0, 100))
    p.rr((14, 14, pw + 14, ph + 14), 6, fill=T["paper"])
    p.tx((14 + pw / 2, 14 + 26 * U), (v.get("title") or "СПИСОК").upper()[:22], 30 * U, "#3b3a36", "mm")
    rows = 12
    rh = (ph - 90 * U) / rows
    for i in range(rows):
        y = 14 + 66 * U + i * rh
        p.ln([(14 + 28 * U, y + rh * 0.85), (14 + pw - 28 * U, y + rh * 0.85)], "#c9bc98", 1.4 * U)
        p.tx((14 + 30 * U, y + rh * 0.5), "%02d." % (i + 1), 15 * U, "#a99f84", "lm", heavy=False)
    sp = [Sprite(p.done().rotate(1.2, resample=Image.BICUBIC, expand=False), bx + (bw - pw) // 2 - 14, by - 6, 0, "rise", 0.5)]
    times = _reveal(len(items), dur)
    for i, it in enumerate(items):
        y = 14 + 66 * U + i * rh
        size = min(26 * U, rh * 0.62)
        t = Pen(pw, int(rh) + 6)
        it, mark = _tick_cross_split(it)
        t.tx((70 * U, rh * 0.5), it[:34], size, T["ink"], "lm", heavy=False)
        if mark == "ok":
            t.ln([(48 * U, rh * 0.5), (56 * U, rh * 0.72), (68 * U, rh * 0.28)], "#2f9e5e", 3 * U)
        elif mark == "bad":
            tw2 = text_w(it[:34], size, False)
            t.ln([(68 * U, rh * 0.52), (74 * U + tw2, rh * 0.52)], "#c0262b", 2.5 * U)
            t.ln([(46 * U, rh * 0.28), (62 * U, rh * 0.72)], "#c0262b", 3 * U)
            t.ln([(62 * U, rh * 0.28), (46 * U, rh * 0.72)], "#c0262b", 3 * U)
        sp.append(Sprite(t.done(), bx + (bw - pw) // 2, int(by + y - 6), times[i], "wipe", 0.55))
    return sp


def vis_counter(box, v, dur, U, T):
    bx, by, bw, bh = box
    raw = str(v.get("value", "") or "0")
    n0 = _num(raw)
    timer = ":" in raw
    pre = raw[:re.search(r"-?\d", raw).start()] if re.search(r"-?\d", raw) else ""
    post = raw[re.search(r"-?\d+(?:[.,]\d+)?", raw).end():] if re.search(r"\d", raw) else raw
    cx, cy = bx + bw / 2, by + bh * 0.42
    ring = Pen(int(bw * 0.9), int(bw * 0.9))
    r = bw * 0.44
    ring.el((bw * 0.45 - r, bw * 0.45 - r, bw * 0.45 + r, bw * 0.45 + r), outline=_mix(T["bg"], T["line"], 0.45), w=6 * U)
    ring.el((bw * 0.45 - r * 0.88, bw * 0.45 - r * 0.88, bw * 0.45 + r * 0.88, bw * 0.45 + r * 0.88),
            outline=_mix(T["bg"], T["line"], 0.18), w=2 * U)
    sp = [Sprite(ring.done(), int(cx - bw * 0.45), int(cy - bw * 0.45), 0, "fade", 0.6)]
    size = 150 * U if len(raw) <= 4 else 110 * U if len(raw) <= 7 else 80 * U
    cache = {}

    def dyn(lt):
        if timer or n0 is None:
            s = raw
        else:
            p_ = min(1.0, lt / max(0.8, dur * 0.65))
            e = 1 - (1 - p_) ** 3
            val = n0 * e
            s = pre + (str(int(round(val))) if abs(n0 - round(n0)) < 1e-9 else ("%.1f" % val)) + post
        if s not in cache:
            w_ = int(text_w(s, size) + 40 * U)
            pen = Pen(w_, int(size * 1.4))
            pen.tx((w_ / 2, size * 0.7), s, size, T["gold"], "mm", stroke=3 * U, sfill="#05070c")
            cache[s] = pen.done()
        return cache[s]
    probe = Pen(int(bw), int(size * 1.4))
    sp.append(Sprite(None, int(bx), int(cy - size * 0.7), 0.15, "none", 0.01, dyn=lambda lt: _center(dyn(lt), int(bw))))
    if v.get("title"):
        t = Pen(int(bw), int(40 * U))
        t.tx((bw / 2, 20 * U), str(v["title"]).upper()[:40], 24 * U, T["dim"], "mm", heavy=False)
        sp.append(Sprite(t.done(), bx, int(cy - bw * 0.45 - 46 * U), 0.2, "fade", 0.4))
    unit = (v.get("items") or [""])[0] if v.get("items") else v.get("unit", "")
    if unit:
        ls = wrap_lines(str(unit).upper(), 28 * U, bw * 0.84, True, 2)
        t = Pen(int(bw), int(len(ls) * 36 * U + 10))
        for j, l_ in enumerate(ls):
            t.tx((bw / 2, 18 * U + j * 36 * U), l_, 28 * U, T["line"], "mm")
        sp.append(Sprite(t.done(), bx, int(cy + size * 0.62), 0.5, "rise", 0.45))
    return sp


def _center(img, w):
    out = Image.new("RGBA", (w, img.height), (0, 0, 0, 0))
    out.paste(img, ((w - img.width) // 2, 0), img)
    return out


def vis_cards(box, v, dur, U, T):
    bx, by, bw, bh = box
    items = [str(x) for x in v.get("items", [])][:3] or ["?"]
    n = len(items)
    cols = [T["blue"], T["gold"], T["red"]]
    sp = []
    times = _reveal(n, dur)
    horiz = n == 2 and bw > bh * 0.5
    if horiz:
        cw, ch = int(bw * 0.46), int(bh * 0.5)
    else:
        cw, ch = int(bw * 0.9), int(bh * 0.28)
    for i, it in enumerate(items):
        val, _, lab = it.partition("|")
        if horiz:
            x, y = bx + int(bw * (0.02 + i * 0.5)), by + int(bh * 0.18)
        else:
            x, y = bx + (bw - cw) // 2, by + int(bh * (0.02 + i * 0.33))
        p = Pen(cw, ch)
        p.rr((0, 0, cw, ch), 14 * U, fill=T["panel"], outline=_mix(T["panel"], cols[i], 0.55), w=3 * U)
        size = min(88 * U, cw * 0.8 / max(len(val.strip()), 1) * 1.7)
        p.tx((cw / 2, ch * 0.42), val.strip(), size, cols[i], "mm", stroke=2 * U, sfill="#05070c")
        for j, l_ in enumerate(wrap_lines(lab.strip().upper(), 20 * U, cw * 0.86, False, 2)):
            p.tx((cw / 2, ch * 0.76 + j * 26 * U), l_, 20 * U, T["line"], "mm", heavy=False)
        sp.append(Sprite(p.done(), x, y, times[i], "pop", 0.45))
    return sp


def _setting_layer(kind, bw, bh, U, T, dyn_door=False):
    """Фон-декорация сцены. Возвращает (картинка, y земли)."""
    p = Pen(bw, bh)
    ground = bh * 0.84
    if kind == "city":
        for i in range(bh):
            k = i / bh
            col = _mix("#e0904a", "#3a2a5a", min(1, k * 1.15))
            p.d.rectangle((0, i * SS, bw * SS, (i + 1) * SS), fill=col)
        p.el((bw * 0.62, bh * 0.24, bw * 0.62 + 90 * U, bh * 0.24 + 90 * U), fill="#f5dfa0")
        rnd = [(0.00, .30, .12), (.10, .45, .1), (.20, .22, .13), (.33, .5, .11), (.47, .3, .12), (.6, .38, .1),
               (.72, .26, .14), (.86, .42, .14)]
        for x, h, w in rnd:
            p.rr((bw * x, bh * (0.84 - h), bw * (x + w), bh * 0.85), 2, fill="#171c33")
            for r_ in range(6):
                for c_ in range(2):
                    if (r_ * 3 + c_ + int(x * 10)) % 3 == 0:
                        yy = bh * (0.84 - h) + 14 * U + r_ * 26 * U
                        if yy < ground - 20:
                            p.rr((bw * x + 10 * U + c_ * 22 * U, yy, bw * x + 22 * U + c_ * 22 * U, yy + 12 * U), 1, fill="#e8b84a")
        p.rr((0, ground, bw, bh), 0, fill="#101426")
    elif kind == "door":
        p.rr((0, 0, bw, ground), 0, fill=_mix(T["bg2"], T["panel"], 0.5))
        p.rr((0, ground, bw, bh), 0, fill=_mix(T["bg"], "#000000", 0.3))
        if dyn_door:
            return p.done(), ground
        dw, dh = bw * 0.36, ground * 0.82
        dx = bw * 0.46
        p.rr((dx - 10 * U, ground - dh - 10 * U, dx + dw + 10 * U, ground), 3, fill="#2a1d14")
        p.rr((dx, ground - dh, dx + dw, ground), 3, fill="#6b4a2f")
        for (a, b, c, d_) in ((0.12, 0.08, 0.88, 0.42), (0.12, 0.5, 0.88, 0.9)):
            p.rr((dx + dw * a, ground - dh + dh * b, dx + dw * c, ground - dh + dh * d_), 3,
                 outline="#4a321f", w=3 * U)
        p.el((dx + dw * 0.82 - 9 * U, ground - dh * 0.46 - 9 * U, dx + dw * 0.82 + 9 * U, ground - dh * 0.46 + 9 * U), fill="#c9c2b0")
        p.el((dx + dw * 0.5 - 10 * U, ground - dh * 0.8 - 10 * U, dx + dw * 0.5 + 10 * U, ground - dh * 0.8 + 10 * U), fill="#171008")
    elif kind == "window":
        p.rr((0, 0, bw, bh), 0, fill=_mix(T["bg2"], T["panel"], 0.4))
        wx0, wy0, wx1, wy1 = bw * 0.06, bh * 0.02, bw * 0.94, bh * 0.62
        p.rr((wx0, wy0, wx1, wy1), 6, fill="#27406b", outline="#c9d1e6", w=6 * U)
        p.ln([((wx0 + wx1) / 2, wy0), ((wx0 + wx1) / 2, wy1)], "#c9d1e6", 6 * U)
        for i in range(26):
            x = wx0 + 20 * U + (i * 53 % int(wx1 - wx0 - 40 * U))
            y = wy0 + 20 * U + (i * 37 % int(wy1 - wy0 - 40 * U))
            p.el((x, y, x + 5 * U, y + 5 * U), fill="#e8f0ff")
        p.rr((0, bh * 0.62, bw, bh), 0, fill="#7a6a58")
        ground = bh * 0.9
    elif kind == "stairs":
        p.rr((0, 0, bw, bh), 0, fill=_mix(T["bg2"], T["panel"], 0.3))
        lx0, lx1 = bw * 0.34, bw * 0.66
        p.rr((lx0, 0, lx0 + 12 * U, bh), 3, fill="#8a8f9c")
        p.rr((lx1 - 12 * U, 0, lx1, bh), 3, fill="#8a8f9c")
        y = 10
        while y < bh:
            p.rr((lx0, y, lx1, y + 8 * U), 2, fill="#8a8f9c")
            y += 46 * U
        ground = bh * 0.97
    elif kind == "truck":
        p.rr((0, 0, bw, ground), 0, fill=_mix("#2a2f55", "#d08a4a", 0.15))
        p.rr((0, ground, bw, bh), 0, fill="#101426")
        tx0, ty1 = bw * 0.05, ground
        p.rr((tx0, ty1 - bh * 0.4, tx0 + bw * 0.5, ty1 - 14 * U), 6, fill="#4f6038")
        p.rr((tx0 + bw * 0.5, ty1 - bh * 0.3, tx0 + bw * 0.72, ty1 - 14 * U), 8, fill="#5d7243")
        p.rr((tx0 + bw * 0.6, ty1 - bh * 0.27, tx0 + bw * 0.7, ty1 - bh * 0.17), 4, fill="#9fc4e8")
        for wx in (0.12, 0.38, 0.62):
            p.el((tx0 + bw * wx - 24 * U, ty1 - 40 * U, tx0 + bw * wx + 24 * U, ty1 + 8 * U), fill="#0b0d14")
        p.el((tx0 + bw * 0.72, ty1 - bh * 0.12, tx0 + bw * 0.72 + 26 * U, ty1 - bh * 0.12 + 26 * U), fill="#f5e6a0")
    elif kind == "road":
        p.rr((0, 0, bw, ground), 0, fill=_mix(T["bg2"], "#2a3558", 0.5))
        p.rr((0, ground, bw, bh), 0, fill="#0c0f1a")
        for i in range(6):
            p.rr((bw * (0.05 + i * 0.17), ground + bh * 0.08, bw * (0.05 + i * 0.17 + 0.09), ground + bh * 0.1), 3, fill="#c9c2a0")
    elif kind == "corridor":
        p.rr((0, 0, bw, bh), 0, fill=_mix(T["bg"], T["bg2"], 0.5))
        p.pg([(0, 0), (bw * 0.3, bh * 0.25), (bw * 0.3, bh * 0.75), (0, bh)], _mix(T["bg2"], T["panel"], 0.5))
        p.pg([(bw, 0), (bw * 0.7, bh * 0.25), (bw * 0.7, bh * 0.75), (bw, bh)], _mix(T["bg2"], T["panel"], 0.5))
        p.pg([(0, bh), (bw * 0.3, bh * 0.75), (bw * 0.7, bh * 0.75), (bw, bh)], "#0c0f1a")
        p.rr((bw * 0.42, bh * 0.38, bw * 0.58, bh * 0.75), 2, fill="#4a321f")
        ground = bh * 0.9
    else:  # room
        p.rr((0, 0, bw, ground), 0, fill=_mix(T["bg2"], T["panel"], 0.4))
        p.rr((0, ground, bw, bh), 0, fill=_mix(T["bg"], "#000000", 0.3))
        p.el((bw * 0.18, ground - 150 * U, bw * 0.18 + 160 * U, ground + 10 * U), fill=_hex(T["gold"], 40))
        p.rr((bw * 0.18 + 76 * U, ground - 40 * U, bw * 0.18 + 86 * U, ground), 2, fill=T["paper"])
        p.pg([(bw * 0.18 + 81 * U, ground - 70 * U), (bw * 0.18 + 90 * U, ground - 42 * U), (bw * 0.18 + 72 * U, ground - 42 * U)], T["gold"])
    return p.done(), ground


# ---------------------------------------------------------------- рисовальщик с учётом стиля
class Dr:
    """Рисует примитивы в выбранном стиле: плоская заливка, контур (стикман, мел) или комикс."""

    def __init__(self, p, T, U):
        self.p, self.T, self.U = p, T, U
        self.mode = T.get("mode", "flat")
        self.ink = T["line"] if self.mode == "outline" else "#111111"
        self.night = T.get("style") == "night"
        self.ow = 3.2 * U

    def col(self, c):
        if self.night and self.mode == "flat":
            return _mix(c, self.T["bg"], 0.5)
        if self.T.get("style") == "warm":
            return _mix(c, "#a8682a", 0.22)
        return c

    def _fo(self, c, acc):
        if self.mode == "flat":
            return self.col(c), None, 0
        if self.mode == "comic":
            return c, self.ink, self.ow
        return (c if acc else self.T["bg2"]), self.ink, self.ow

    def rect(self, box, c, r=0, acc=False):
        f, o, w = self._fo(c, acc)
        self.p.rr(box, r, fill=f, outline=o, w=w)

    def ell(self, box, c, acc=False):
        f, o, w = self._fo(c, acc)
        self.p.el(box, fill=f, outline=o, w=w)

    def poly(self, pts, c, acc=False):
        f, o, w = self._fo(c, acc)
        self.p.pg(pts, f)
        if o:
            self.p.ln(list(pts) + [pts[0]], o, w)

    def ln(self, pts, w, c="#333333", acc=False):
        col = c if (self.mode == "flat" or acc) else self.ink
        self.p.ln(pts, self.col(col) if self.mode == "flat" else col, w)

    def glow(self, cx, cy, r, c="#ffe9a0", a=70):
        if self.mode == "outline":
            self.p.el((cx - r, cy - r, cx + r, cy + r), outline=self.ink, w=1.5 * self.U)
            return
        self.p.el((cx - r, cy - r, cx + r, cy + r), fill=_hex(c, a))
        self.p.el((cx - r * 0.6, cy - r * 0.6, cx + r * 0.6, cy + r * 0.6), fill=_hex(c, a))


# ---------------------------------------------------------------- герои с лицами и стикманы
CHAR_LOOK = {"hero": dict(jk="#3f7fd6", pn="#2a3550", hr="#2b1b12", ac="#e5483b"),
             "old": dict(jk="#7a8c4b", pn="#4a4f40", hr="#d8d8d8", ac="#c8a45a", beard=True),
             "kid": dict(jk="#e5483b", pn="#2f4a8a", hr="#5a3318", ac="#f3b52e", scale=0.64),
             "woman": dict(jk="#9b59b6", pn="#2f3a5a", hr="#5b2e1a", ac="#f3b52e", long=True),
             "dark": dict(jk="#0b0d12", pn="#0b0d12", hr="#0b0d12", ac="#0b0d12", dark=True)}
_DEFAULT_LOOK = {k: dict(v) for k, v in CHAR_LOOK.items()}
HERO_COLORS = {"чёрные": "#1a1410", "тёмно-каштановые": "#2b1b12", "каштановые": "#5a3318", "рыжие": "#b5532a",
               "русые": "#a47a45", "блонд": "#d9b86a", "седые": "#d8d8d8", "синие": "#2f4a8a", "розовые": "#d9758a"}
HERO_CLOTHES = {"синяя": "#3f7fd6", "красная": "#e5483b", "жёлтая": "#f3b52e", "зелёная": "#3f8a5a", "оливковая": "#7a8c4b",
                "фиолетовая": "#9b59b6", "оранжевая": "#e8892f", "серая": "#7a8090", "чёрная": "#23252d", "белая": "#e8e8ee",
                "бордовая": "#8a2a3a", "коричневая": "#7a5a3a"}
HERO_SKIN = {"светлая": "#f3e6d7", "тёплая": "#e8c39e", "смуглая": "#c68b5e", "тёмная": "#8a5a3a", "очень светлая": "#fbeee0"}
HERO_HATS = {"нет": "", "кепка": "cap", "шляпа": "hat", "шапка": "beanie"}
HERO_HAIR = {"короткие": "short", "длинные": "long", "лысый": "bald"}


def register_cast(cast):
    """Герои проекта: главный герой заменяет «hero», остальные находятся в тексте кадра по имени."""
    for k in list(CHAR_LOOK):
        if k not in _DEFAULT_LOOK:
            del CHAR_LOOK[k]
    for k, v in _DEFAULT_LOOK.items():
        CHAR_LOOK[k] = dict(v)
    CAST.clear()
    for h in cast or []:
        try:
            base = h.get("base") if h.get("base") in _DEFAULT_LOOK else "hero"
            look = dict(_DEFAULT_LOOK[base])
            look.update(jk=h.get("jacket") or look["jk"], pn=h.get("pants") or look["pn"], hr=h.get("hair") or look["hr"])
            if h.get("skin"):
                look["skin"] = h["skin"]
            hs = h.get("hair_style") or ("long" if look.get("long") else "short")
            look["long"] = hs == "long"
            look["hair_style"] = hs
            look["glasses"] = bool(h.get("glasses"))
            look["beard"] = bool(h.get("beard"))
            look["hat"] = h.get("hat") or ""
            look["scarf"] = bool(h.get("scarf"))
            if h.get("scale"):
                look["scale"] = float(h["scale"])
            nm = str(h.get("name") or "").strip().lower()
            if not nm:
                continue
            CHAR_LOOK[nm] = look
            CAST[nm] = look
            if h.get("main"):
                CHAR_LOOK["hero"] = look
        except Exception:
            continue


HEROES_FILE = OUT_ROOT / "heroes.json"


def load_heroes():
    try:
        d = json.loads(HEROES_FILE.read_text(encoding="utf-8"))
        return [h for h in d if isinstance(h, dict) and str(h.get("name") or "").strip()]
    except Exception:
        return []


def save_heroes(lst):
    try:
        HEROES_FILE.parent.mkdir(parents=True, exist_ok=True)
        HEROES_FILE.write_text(json.dumps(lst, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _inv(d, val):
    return next((k for k, v in d.items() if v == val), "")


def cast_doc(cast):
    """Короткое описание героев для Claude."""
    rows = []
    for h in cast or []:
        nm = str(h.get("name") or "").strip()
        if not nm:
            continue
        bits = [{"hero": "парень", "old": "пожилой", "kid": "ребёнок", "woman": "женщина"}.get(h.get("base"), "человек")]
        c = _inv(HERO_CLOTHES, h.get("jacket"))
        if c:
            bits.append(c + " куртка")
        if h.get("glasses"):
            bits.append("очки")
        if h.get("beard"):
            bits.append("борода")
        if h.get("hat"):
            bits.append({"cap": "кепка", "hat": "шляпа", "beanie": "шапка"}.get(h["hat"], ""))
        main_ = ' (MAIN hero, same as "hero")' if h.get("main") else ""
        rows.append("- " + nm + main_ + ": " + ", ".join(b for b in bits if b))
    return "\n".join(rows)


POSE_WORDS = (("scared", ("страш", "ужас", "испуг", "боял", "крич", "крик", "паник", "дрож", "scream", "afraid", "fear")),
              ("run", ("бежа", "бег", "побеж", "помчал", "run", "sprint")),
              ("walk", ("шёл", "шел", "идёт", "идет", "шаг", "пошёл", "пошел", "вышел", "спуст", "walk")),
              ("wave", ("привет", "помах", "махал", "wave", "hello")),
              ("point", ("показ", "указ", "смотр", "взгляд", "point", "look")),
              ("talk", ("сказал", "говор", "ответ", "шепн", "спрос", "said", "tell")))


def infer_pose(text):
    t = str(text or "").lower()
    for pose, ws in POSE_WORDS:
        if any(w in t for w in ws):
            return pose
    return "idle"


def _pose_angles(pose, lt):
    """Углы суставов (градусы, 0 = вниз, 90 = вправо, 180 = вверх) и покачивание корпуса."""
    s = math.sin
    a = dict(la=(-9, -5), ra=(9, 5), ll=(-4, -4), rl=(4, 4), bob=s(lt * 2.1) * 0.004, lean=0.0, shk=0.0)
    if pose == "talk":
        g = s(lt * 3.1)
        a["ra"] = (38 + 24 * g, 78 + 28 * s(lt * 3.1 + 1))
        a["la"] = (-12 + 6 * s(lt * 1.7), -20)
    elif pose in ("walk", "run"):
        w = lt * (7.2 if pose == "walk" else 11.0)
        amp, arm = (26, 24) if pose == "walk" else (44, 52)
        sw = s(w)
        a["ll"] = (sw * amp, sw * amp - max(0.0, -s(w + 1.2)) * (24 if pose == "walk" else 50))
        a["rl"] = (-sw * amp, -sw * amp - max(0.0, s(w + 1.2)) * (24 if pose == "walk" else 50))
        base = 0 if pose == "walk" else 55
        a["la"] = (-sw * arm - 6, -sw * arm - 6 + base)
        a["ra"] = (sw * arm + 6, sw * arm + 6 + base)
        a["bob"] = abs(s(w)) * (0.012 if pose == "walk" else 0.022)
        a["lean"] = 0.0 if pose == "walk" else 0.05
    elif pose == "wave":
        a["ra"] = (150, 150 + 26 * s(lt * 9))
    elif pose == "point":
        a["ra"] = (92, 90)
        a["la"] = (-8, -5)
    elif pose == "scared":
        a["la"] = (-150, -120 + 9 * s(lt * 23))
        a["ra"] = (150, 120 - 9 * s(lt * 23))
        a["ll"], a["rl"] = (-12, 10), (12, -10)
        a["shk"] = s(lt * 47) * 0.006
    return a


def _lim(sx, sy, ang_u, ang_l, l1, l2):
    r1, r2 = math.radians(ang_u), math.radians(ang_l)
    ex, ey = sx + l1 * math.sin(r1), sy + l1 * math.cos(r1)
    return (ex, ey), (ex + l2 * math.sin(r2), ey + l2 * math.cos(r2))


_CHAR_CACHE = {}


def char_img(hh, role, T, pose, lt, talk=True, flip=False):
    """Кадр героя. Картинки кэшируются по округлённым параметрам, поэтому движение идёт без лишней нагрузки."""
    L = CHAR_LOOK.get(role, CHAR_LOOK["hero"])
    ang = _pose_angles(pose, lt)
    blink = (lt % 3.4) < 0.12
    speaking = talk and pose in ("talk", "scared", "idle", "point", "wave") and (math.sin(lt * 13) + math.sin(lt * 7.3) > 0.5)
    key = (int(hh), role, tuple(sorted((k_, str(v_)) for k_, v_ in L.items())), T.get("style"), T["line"], T["skin"], pose, tuple(int(round(v / 4.0)) for k in ("la", "ra", "ll", "rl") for v in ang[k]),
           int(ang["bob"] * 600), int(ang["lean"] * 100), int(ang["shk"] * 700), blink, bool(speaking), flip)
    im = _CHAR_CACHE.get(key)
    if im is not None:
        return im
    if len(_CHAR_CACHE) > 320:
        _CHAR_CACHE.clear()
    sc_ = L.get("scale", 1.0)
    H_ = int(hh * sc_)
    W_ = int(H_ * 0.92)
    p = Pen(W_, H_)
    mode, fig = T.get("mode", "flat"), T.get("fig", "face")
    ink = "#111111" if mode == "comic" else T["line"]
    dark = L.get("dark")
    cx = W_ / 2 + ang["shk"] * H_ + ang["lean"] * H_ * 0.3
    top = ang["bob"] * H_
    stick = fig == "stick"
    ow = H_ * 0.012 if mode == "comic" else 0
    skin = (L.get("skin") if mode != "outline" else None) or T["skin"]
    if dark:
        skin = "#0b0d12"
    if T.get("gray"):
        skin = _mix(skin, "#8a8a8a", 0.8) if mode != "outline" else skin
    hr = H_ * (0.098 if stick else 0.118)
    hy = H_ * 0.13 + top
    sy, hipy = H_ * 0.30 + top, H_ * 0.60 + top * 0.6
    hip = (cx - ang["lean"] * H_ * 0.35, hipy)
    sh = (cx, sy)
    lw = H_ * (0.03 if stick else 0.085)
    aw = H_ * (0.03 if stick else 0.058)

    def PL(pts, w, col):
        p.ln(pts, col, w)

    def LN(pts, w, col):
        if mode == "comic" and not stick:
            p.ln(pts, "#111111", w + H_ * 0.03)
        p.ln(pts, col, w)

    col_j = ink if stick else L["jk"]
    col_p = ink if stick else L["pn"]
    if dark:
        col_j = col_p = "#0b0d12" if not stick else ink
    # ноги
    for side, key_ in ((-1, "ll"), (1, "rl")):
        hp = (hip[0] + side * H_ * (0.0 if stick else 0.045), hip[1])
        k_, f_ = _lim(hp[0], hp[1], ang[key_][0], ang[key_][1], H_ * 0.2, H_ * 0.2)
        LN([hp, k_, f_], lw, col_p)
        if not stick:
            fx_ = f_[0] + (H_ * 0.025)
            p.el((fx_ - H_ * 0.05, f_[1] - H_ * 0.018, fx_ + H_ * 0.06, f_[1] + H_ * 0.03), fill="#14161d" if not dark else "#05070c",
                 outline="#111111" if mode == "comic" else None, w=ow)
    # торс
    if stick:
        LN([(cx, sy - H_ * 0.015), hip], H_ * 0.03, ink)
        if (L.get("scarf") or role == "hero") and not dark:
            LN([(cx - H_ * 0.05, sy - H_ * 0.02), (cx + H_ * 0.05, sy - H_ * 0.02)], H_ * 0.035, L["ac"])
    else:
        LN([(cx, sy + H_ * 0.02), (hip[0], hip[1] - H_ * 0.02)], H_ * 0.215, col_j)
    # волосы за головой
    if L.get("long") and not stick and not dark:
        p.rr((cx - hr * 1.12, hy - hr * 0.5, cx + hr * 1.12, hy + hr * 2.1), hr * 0.6, fill=L["hr"])
    # руки
    for side, key_ in ((-1, "la"), (1, "ra")):
        sp_ = (cx + side * H_ * (0.0 if stick else 0.085), sy + H_ * 0.02)
        e_, h_ = _lim(sp_[0], sp_[1], ang[key_][0], ang[key_][1], H_ * 0.16, H_ * 0.15)
        LN([sp_, e_, h_], aw, col_j if not stick else ink)
        if not stick:
            p.el((h_[0] - H_ * 0.034, h_[1] - H_ * 0.034, h_[0] + H_ * 0.034, h_[1] + H_ * 0.034), fill=skin,
                 outline="#111111" if mode == "comic" else None, w=ow)
    # шея и голова
    if not stick:
        LN([(cx, hy + hr * 0.7), (cx, sy)], H_ * 0.05, skin)
    if stick or mode == "comic":
        p.el((cx - hr, hy - hr, cx + hr, hy + hr), fill=skin, outline=ink if stick else "#111111",
             w=H_ * 0.03 if stick else H_ * 0.014)
    else:
        p.el((cx - hr, hy - hr, cx + hr, hy + hr), fill=skin)
    if not dark and not stick:
        if L.get("hair_style") != "bald":
            p.d.pieslice([(cx - hr * 1.04) * SS, (hy - hr * 1.06) * SS, (cx + hr * 1.04) * SS, (hy + hr * 1.0) * SS],
                         185, 355, fill=L["hr"])
        if L.get("beard"):
            p.d.pieslice([(cx - hr * 0.95) * SS, (hy - hr * 0.2) * SS, (cx + hr * 0.95) * SS, (hy + hr * 1.15) * SS],
                         10, 170, fill=L["hr"])
    elif not dark and stick:
        if L.get("long"):
            PL([(cx + hr * 0.9, hy - hr * 0.3), (cx + hr * 1.7, hy + hr * 0.9)], H_ * 0.03, ink)
        if L.get("beard"):
            PL([(cx - hr * 0.55, hy + hr * 0.45), (cx + hr * 0.55, hy + hr * 0.45)], H_ * 0.02, ink)
        if L.get("scale", 1) < 1:
            PL([(cx, hy - hr), (cx, hy - hr * 1.35)], H_ * 0.025, ink)
    # лицо
    scared = pose == "scared"
    ex = hr * 0.42
    ey = hy - hr * 0.05
    if dark:
        for sg in (-1, 1):
            p.el((cx + sg * ex - hr * 0.16, ey - hr * 0.12, cx + sg * ex + hr * 0.16, ey + hr * 0.2), fill="#f3f3f3")
    elif stick:
        for sg in (-1, 1):
            if blink:
                PL([(cx + sg * ex - hr * 0.15, ey), (cx + sg * ex + hr * 0.15, ey)], H_ * 0.014, ink)
            else:
                rr_ = hr * (0.2 if scared else 0.13)
                p.el((cx + sg * ex - rr_, ey - rr_, cx + sg * ex + rr_, ey + rr_), fill=ink)
    else:
        for sg in (-1, 1):
            if blink:
                PL([(cx + sg * ex - hr * 0.2, ey), (cx + sg * ex + hr * 0.2, ey)], H_ * 0.012, "#2a1b14")
            else:
                er = hr * (0.27 if scared else 0.2)
                p.el((cx + sg * ex - er, ey - er * 1.15, cx + sg * ex + er, ey + er * 1.15), fill="#ffffff",
                     outline="#111111" if mode == "comic" else None, w=ow * 0.7)
                pr_ = er * 0.5
                p.el((cx + sg * ex + er * 0.25 - pr_, ey - pr_, cx + sg * ex + er * 0.25 + pr_, ey + pr_ * 1.1), fill="#14161d")
            by_ = ey - hr * (0.5 if scared else 0.38)
            ang_ = -0.22 * sg if scared else 0.1 * sg
            PL([(cx + sg * ex - hr * 0.25, by_ + sg * ang_ * hr * 0.5), (cx + sg * ex + hr * 0.25, by_ - sg * ang_ * hr * 0.5)],
                 H_ * 0.014, L["hr"] if role != "old" else "#8a8a8a")
    my = hy + hr * 0.45
    mcol = ink if stick else "#5a2a22"
    if not dark:
        if speaking or scared:
            mw_ = hr * (0.34 if scared else 0.26)
            mh_ = hr * (0.42 if scared else 0.3) * (1 if speaking or scared else 0.5)
            p.el((cx - mw_, my - mh_ * 0.4, cx + mw_, my + mh_), fill="#4a1c18" if not stick else None,
                 outline=ink if stick else None, w=H_ * 0.014 if stick else 0)
        else:
            PL([(cx - hr * 0.26, my), (cx - hr * 0.1, my + hr * 0.1), (cx + hr * 0.1, my + hr * 0.1), (cx + hr * 0.26, my)],
                 H_ * 0.014, mcol)
    if not dark and L.get("glasses"):
        gr = hr * 0.34
        for sg in (-1, 1):
            p.el((cx + sg * ex - gr, ey - gr, cx + sg * ex + gr, ey + gr), outline="#15151a" if mode != "outline" or not _is_dark(T["bg"]) else ink, w=H_ * 0.012)
        PL([(cx - ex + gr, ey), (cx + ex - gr, ey)], H_ * 0.01, "#15151a" if not _is_dark(T["bg"]) or mode != "outline" else ink)
    hat = L.get("hat")
    if hat and not dark:
        hc = L.get("hat_c") or L["ac"]
        hc = ink if stick else hc
        if hat == "cap":
            p.d.pieslice([(cx - hr * 1.08) * SS, (hy - hr * 1.12) * SS, (cx + hr * 1.08) * SS, (hy + hr * 0.7) * SS], 180, 360, fill=hc)
            p.rr((cx - hr * 0.2, hy - hr * 0.3, cx + hr * 1.5, hy - hr * 0.1), hr * 0.1, fill=hc)
        elif hat == "hat":
            p.el((cx - hr * 1.5, hy - hr * 0.55, cx + hr * 1.5, hy - hr * 0.2), fill=hc)
            p.rr((cx - hr * 0.85, hy - hr * 1.5, cx + hr * 0.85, hy - hr * 0.35), hr * 0.15, fill=hc)
        else:
            p.d.pieslice([(cx - hr * 1.06) * SS, (hy - hr * 1.3) * SS, (cx + hr * 1.06) * SS, (hy + hr * 0.5) * SS], 180, 360, fill=hc)
            p.el((cx - hr * 0.2, hy - hr * 1.5, cx + hr * 0.2, hy - hr * 1.15), fill=hc)
    if not stick and L.get("scarf") and not dark:
        LN([(cx - hr * 0.7, hy + hr * 1.05), (cx + hr * 0.7, hy + hr * 1.05)], H_ * 0.045, L["ac"])
    img = p.done()
    if T.get("gray"):
        a_ = img.getchannel("A")
        img = ImageOps.grayscale(img.convert("RGB")).convert("RGBA")
        img.putalpha(a_)
    if flip:
        img = ImageOps.mirror(img)
    _CHAR_CACHE[key] = img
    return img


_CLOSE = {}


def closeup_img(w, role, T, pose, lt):
    """Крупный план лица героя: огромная голова на всю ширину кадра."""
    key = (int(w), role, pose, int(lt * 8), T.get("style"))
    if key in _CLOSE:
        return _CLOSE[key]
    if len(_CLOSE) > 80:
        _CLOSE.clear()
    big = char_img(int(w * 3.0), role, T, "idle" if pose not in ("scared", "talk") else pose, lt)
    cw_ = big.width
    box = (int(cw_ * 0.5 - w * 0.5), 0, int(cw_ * 0.5 + w * 0.5), int(w * 1.12))
    im = big.crop(box)
    _CLOSE[key] = im
    return im


def char_sprite(fh, role, T, pose, t0, x, y, flip=False, phase=0.0, path=None):
    """Спрайт с живым героем. Размер берём у пробного кадра, чтобы разместить его на земле."""
    probe = char_img(fh, role, T, "idle", 0.0)
    sp = Sprite(probe, int(x), int(y), t0, "rise", 0.5,
                dyn=lambda lt, fh=fh, role=role, T=T, pose=pose, flip=flip, ph=phase: char_img(fh, role, T, pose, lt + ph, True, flip))
    sp.path = path
    return sp


# ---------------------------------------------------------------- окружения для всех стилей
def _grad(p, bw, h, c0, c1, y0=0):
    for i in range(int(h)):
        p.d.rectangle((0, (y0 + i) * SS, bw * SS, (y0 + i + 1) * SS), fill=_mix(c0, c1, i / max(h, 1)))


def _env_layer(kind, bw, bh, U, T, dyn_door=False):
    """Фон-декорация сцены в любом стиле. Возвращает (картинка, y земли)."""
    p = Pen(bw, bh)
    d = Dr(p, T, U)
    mode = d.mode
    outl = mode == "outline"
    ground = bh * 0.84
    rnd = random.Random(kind)
    prod = ["#e5483b", "#f3b52e", "#4a8fe0", "#2f9e5e", "#e8892f", "#9b59b6", "#f1e6c9"]

    def bgfill(c):
        if outl:
            p.rr((0, 0, bw, bh), 0, fill=T["bg2"])
        elif c:
            p.rr((0, 0, bw, bh), 0, fill=d.col(c))

    def floor(y, c):
        if outl:
            p.ln([(0, y), (bw, y)], d.ink, d.ow)
            for i in range(9):
                x = bw * i / 8
                p.ln([(x, y + 6 * U), (x - 14 * U + bw * 0.0, y + 20 * U)], d.ink, 1.5 * U)
        else:
            d.rect((0, y, bw, bh), c)

    if kind == "city":
        if outl:
            bgfill("")
        else:
            _grad(p, bw, bh, d.col("#f0a35c"), d.col("#4a3a7a"))
        d.glow(bw * 0.7, bh * 0.28, 70 * U, "#fff0b0", 90)
        d.ell((bw * 0.7 - 45 * U, bh * 0.28 - 45 * U, bw * 0.7 + 45 * U, bh * 0.28 + 45 * U), "#fff0b0", True)
        for x, h, w in [(0.0, .30, .12), (.10, .46, .1), (.2, .24, .13), (.33, .52, .11), (.47, .32, .12), (.6, .4, .1),
                        (.72, .28, .14), (.86, .44, .14)]:
            d.rect((bw * x, bh * (0.84 - h), bw * (x + w), bh * 0.85), "#2a2750")
            for r_ in range(7):
                for c_ in range(2):
                    if (r_ * 3 + c_ + int(x * 10)) % 3 == 0:
                        yy = bh * (0.84 - h) + 14 * U + r_ * 26 * U
                        if yy < ground - 20:
                            d.rect((bw * x + 10 * U + c_ * 22 * U, yy, bw * x + 22 * U + c_ * 22 * U, yy + 12 * U), "#f3c35a", 0, True)
        floor(ground, "#1b1a33")
    elif kind == "door":
        g_, dw, dh, dx = door_geom(bw, bh)
        ground = g_
        bgfill("#6fb7b0")
        floor(ground, "#8b6a4f")
        d.rect((0, ground - 10 * U, bw, ground), "#d9d2c0") if not outl else None
        d.rect((bw * 0.06, ground - dh * 0.62, bw * 0.06 + 70 * U, ground - dh * 0.62 + 90 * U), "#f1e6c9", 3)
        d.rect((bw * 0.06 + 8 * U, ground - dh * 0.62 + 8 * U, bw * 0.06 + 62 * U, ground - dh * 0.62 + 82 * U), "#4a8fe0", 0, True)
        d.rect((dx + dw * 0.1, ground - 10 * U, dx + dw * 0.9, ground + 18 * U), "#9b3a2e", 4, True)
        if not dyn_door:
            d.rect((dx - 10 * U, ground - dh - 10 * U, dx + dw + 10 * U, ground), "#3a2a1c", 3)
            d.rect((dx, ground - dh, dx + dw, ground), "#8a5a34", 3, True)
            for (a, b, c, d_) in ((0.12, 0.08, 0.88, 0.42), (0.12, 0.5, 0.88, 0.9)):
                d.rect((dx + dw * a, ground - dh + dh * b, dx + dw * c, ground - dh + dh * d_), "#7a4c28", 3, True)
            d.ell((dx + dw * 0.82 - 9 * U, ground - dh * 0.46 - 9 * U, dx + dw * 0.82 + 9 * U, ground - dh * 0.46 + 9 * U), "#d8cfa8", True)
    elif kind == "window":
        bgfill("#c9a27a")
        wx0, wy0, wx1, wy1 = bw * 0.1, bh * 0.05, bw * 0.9, bh * 0.6
        d.rect((wx0 - 8 * U, wy0 - 8 * U, wx1 + 8 * U, wy1 + 8 * U), "#f1e6c9", 6)
        d.rect((wx0, wy0, wx1, wy1), "#1f3566", 4, True)
        for i in range(24):
            x = wx0 + 14 * U + (i * 53 % int(wx1 - wx0 - 28 * U))
            y = wy0 + 14 * U + (i * 37 % int(wy1 - wy0 - 28 * U))
            p.el((x, y, x + 4 * U, y + 4 * U), fill=d.ink if outl else "#e8f0ff")
        d.ell((wx1 - 90 * U, wy0 + 20 * U, wx1 - 40 * U, wy0 + 70 * U), "#fff0b0", True)
        d.ln([((wx0 + wx1) / 2, wy0), ((wx0 + wx1) / 2, wy1)], 6 * U, "#f1e6c9")
        d.poly([(wx0 - 8 * U, wy0 - 8 * U), (wx0 + 70 * U, wy0 - 8 * U), (wx0 + 40 * U, wy1 + 8 * U), (wx0 - 8 * U, wy1 + 8 * U)], "#c0392b", True)
        d.poly([(wx1 + 8 * U, wy0 - 8 * U), (wx1 - 70 * U, wy0 - 8 * U), (wx1 - 40 * U, wy1 + 8 * U), (wx1 + 8 * U, wy1 + 8 * U)], "#c0392b", True)
        ground = bh * 0.9
        floor(bh * 0.66, "#7a5a40")
    elif kind == "stairs":
        bgfill("#8d96a8")
        n = 8
        for i in range(n):
            x0 = bw * (0.04 + 0.115 * i)
            top = bh * (0.88 - 0.085 * i)
            d.rect((x0, top, x0 + bw * 0.115 + 1, bh), "#b9bfcc" if i % 2 else "#a5acbb")
        d.ln([(bw * 0.04, bh * 0.7), (bw * 0.96, bh * 0.0)], 5 * U, "#4a5062")
        for i in range(0, n + 1):
            x = bw * (0.04 + 0.115 * i)
            d.ln([(x, bh * (0.7 - 0.085 * i) + 2), (x, bh * (0.88 - 0.085 * i) + 2)], 3 * U, "#4a5062")
        ground = None
    elif kind == "truck":
        bgfill("")
        if not outl:
            _grad(p, bw, ground, d.col("#f0b070"), d.col("#7a8fc8"))
        floor(ground, "#3a3f4e")
        tx0, ty1 = bw * 0.04, ground
        d.rect((tx0, ty1 - bh * 0.42, tx0 + bw * 0.52, ty1 - 16 * U), "#5d7243", 6)
        d.rect((tx0 + bw * 0.52, ty1 - bh * 0.3, tx0 + bw * 0.76, ty1 - 16 * U), "#6c8450", 8)
        d.rect((tx0 + bw * 0.62, ty1 - bh * 0.27, tx0 + bw * 0.73, ty1 - bh * 0.17), "#9fc4e8", 4, True)
        for wx in (0.12, 0.4, 0.64):
            d.ell((tx0 + bw * wx - 28 * U, ty1 - 44 * U, tx0 + bw * wx + 28 * U, ty1 + 12 * U), "#1b1d26", True)
            d.ell((tx0 + bw * wx - 12 * U, ty1 - 28 * U, tx0 + bw * wx + 12 * U, ty1 - 4 * U), "#b0b4c0", True)
        d.glow(tx0 + bw * 0.78, ty1 - bh * 0.1, 40 * U)
    elif kind == "road":
        bgfill("")
        if not outl:
            _grad(p, bw, ground, d.col("#8ecbf0"), d.col("#f6d79a"))
        d.ell((bw * 0.7, bh * 0.1, bw * 0.7 + 80 * U, bh * 0.1 + 80 * U), "#ffe27a", True)
        d.poly([(0, ground), (bw * 0.25, bh * 0.45), (bw * 0.5, ground)], "#6c8aa8")
        d.poly([(bw * 0.35, ground), (bw * 0.7, bh * 0.38), (bw, ground)], "#58789a")
        d.poly([(bw * 0.38, ground), (bw * 0.62, ground), (bw * 0.56, bh * 0.58), (bw * 0.44, bh * 0.58)], "#3a3f4e") if False else None
        d.rect((0, ground, bw, bh), "#3a3f4e")
        for i in range(6):
            d.rect((bw * (0.04 + i * 0.17), ground + bh * 0.07, bw * (0.04 + i * 0.17 + 0.09), ground + bh * 0.09), "#f1e6a0", 3, True)
        ground = bh * 0.9
    elif kind == "corridor":
        bgfill("#9aa4b6")
        d.poly([(0, 0), (bw * 0.3, bh * 0.25), (bw * 0.3, bh * 0.75), (0, bh)], "#b7c0d0")
        d.poly([(bw, 0), (bw * 0.7, bh * 0.25), (bw * 0.7, bh * 0.75), (bw, bh)], "#b7c0d0")
        d.poly([(0, 0), (bw, 0), (bw * 0.7, bh * 0.25), (bw * 0.3, bh * 0.25)], "#7a8398")
        d.poly([(0, bh), (bw * 0.3, bh * 0.75), (bw * 0.7, bh * 0.75), (bw, bh)], "#5a6070")
        d.rect((bw * 0.42, bh * 0.36, bw * 0.58, bh * 0.75), "#8a5a34", 2, True)
        for fx_ in (0.1, 0.22):
            d.poly([(bw * fx_, bh * (0.2 + fx_ * 0.6)), (bw * (fx_ + 0.07), bh * (0.22 + fx_ * 0.55)),
                    (bw * (fx_ + 0.07), bh * (0.64 - fx_ * 0.2)), (bw * fx_, bh * (0.72 - fx_ * 0.1))], "#8a5a34", True)
        d.rect((bw * 0.4, bh * 0.07, bw * 0.6, bh * 0.1), "#fff2b0", 3, True)
        ground = bh * 0.9
    elif kind == "store":
        bgfill("#f1e6c9")
        floor(ground, "#c9ced8")
        for ci in range(3):
            d.rect((bw * (0.1 + ci * 0.3), bh * 0.04, bw * (0.3 + ci * 0.3), bh * 0.07), "#fff7c8", 3, True)
        for r_ in range(3):
            y0 = bh * (0.18 + r_ * 0.21)
            d.rect((bw * 0.02, y0 + bh * 0.15, bw * 0.98, y0 + bh * 0.175), "#6b4a2f", 2)
            for c_ in range(10):
                col = prod[rnd.randrange(len(prod))]
                hh_ = bh * rnd.uniform(0.07, 0.13)
                d.rect((bw * (0.035 + c_ * 0.094), y0 + bh * 0.15 - hh_, bw * (0.035 + c_ * 0.094 + 0.07), y0 + bh * 0.15), col, 3, True)
        d.rect((bw * 0.62, ground - bh * 0.14, bw * 0.98, ground), "#8a5a34", 3)
        d.rect((bw * 0.7, ground - bh * 0.22, bw * 0.8, ground - bh * 0.14), "#4a5062", 3, True)
    elif kind == "aisle":
        bgfill("#eae2cc")
        d.poly([(0, bh * 0.95), (bw * 0.3, bh * 0.72), (bw * 0.7, bh * 0.72), (bw, bh * 0.95), (bw, bh), (0, bh)], "#c9ced8")
        for side in (0, 1):
            def X(u, side=side):
                return bw * 0.3 * u if side == 0 else bw - bw * 0.3 * u
            d.poly([(X(0), bh * 0.05), (X(1), bh * 0.25), (X(1), bh * 0.72), (X(0), bh * 0.95)], "#a98763")
            for j in range(4):
                for k in range(6):
                    u0, u1 = k / 6, (k + 0.78) / 6
                    for_u = lambda u, f: bh * (0.05 + 0.2 * u) + (bh * (0.95 - 0.23 * u) - bh * (0.05 + 0.2 * u)) * f
                    f0, f1 = j / 4 + 0.03, (j + 1) / 4 - 0.05
                    col = prod[(j * 2 + k + side) % len(prod)]
                    d.poly([(X(u0), for_u(u0, f0)), (X(u1), for_u(u1, f0)), (X(u1), for_u(u1, f1)), (X(u0), for_u(u0, f1))], col, True)
        d.rect((bw * 0.3, bh * 0.25, bw * 0.7, bh * 0.72), "#d9ccb0", 0)
        d.rect((bw * 0.42, bh * 0.04, bw * 0.58, bh * 0.065), "#fff7c8", 3, True)
        ground = bh * 0.93
    elif kind == "street":
        bgfill("")
        if not outl:
            _grad(p, bw, ground, d.col("#16204a"), d.col("#3a3a6a"))
        for x, h, w in [(0.0, .5, .2), (.18, .36, .16), (.32, .56, .2), (.5, .4, .17), (.66, .6, .18), (.82, .34, .18)]:
            d.rect((bw * x, bh * (0.84 - h), bw * (x + w), bh * 0.86), "#232a52")
            for r_ in range(8):
                for c_ in range(3):
                    if (r_ + c_ * 2 + int(x * 9)) % 3 == 0:
                        yy = bh * (0.84 - h) + 14 * U + r_ * 24 * U
                        if yy < ground - 20:
                            d.rect((bw * x + 12 * U + c_ * 26 * U, yy, bw * x + 26 * U + c_ * 26 * U, yy + 12 * U), "#f3c35a", 0, True)
        floor(ground, "#2c2f40")
        d.rect((0, ground, bw, ground + 12 * U), "#5a5f70")
        for lx in (0.2, 0.78):
            d.glow(bw * lx, ground - bh * 0.4, 70 * U)
            d.rect((bw * lx - 4 * U, ground - bh * 0.4, bw * lx + 4 * U, ground), "#2a2d3a", 2)
            d.ell((bw * lx - 16 * U, ground - bh * 0.42, bw * lx + 16 * U, ground - bh * 0.38), "#fff2b0", True)
    elif kind == "parking":
        bgfill("#8d93a2")
        d.rect((0, 0, bw, bh * 0.12), "#6a7082")
        for i in range(3):
            d.rect((bw * (0.12 + i * 0.3), bh * 0.12, bw * (0.12 + i * 0.3 + 0.07), ground), "#b5bac6")
            d.rect((bw * (0.1 + i * 0.3), bh * 0.04, bw * (0.2 + i * 0.3), bh * 0.065), "#fff7c8", 3, True)
        floor(ground, "#4a4f5e")
        for i in range(6):
            d.rect((bw * (0.05 + i * 0.17), ground + bh * 0.04, bw * (0.05 + i * 0.17 + 0.02), bh * 0.98), "#f1e6a0", 0, True)
        cx_ = bw * 0.55
        d.rect((cx_, ground - bh * 0.13, cx_ + bw * 0.34, ground - 10 * U), "#c0392b", 14, True)
        d.rect((cx_ + bw * 0.06, ground - bh * 0.21, cx_ + bw * 0.26, ground - bh * 0.12), "#e5675a", 10, True)
        d.rect((cx_ + bw * 0.09, ground - bh * 0.19, cx_ + bw * 0.23, ground - bh * 0.13), "#9fc4e8", 6, True)
        for wx in (0.06, 0.26):
            d.ell((cx_ + bw * wx - 18 * U, ground - 34 * U, cx_ + bw * wx + 18 * U, ground + 2 * U), "#1b1d26", True)
    elif kind == "forest":
        bgfill("")
        if not outl:
            _grad(p, bw, ground, d.col("#14224a"), d.col("#3a5a7a"))
        d.ell((bw * 0.7, bh * 0.08, bw * 0.7 + 70 * U, bh * 0.08 + 70 * U), "#f5ecc0", True)
        floor(ground, "#1f4a33")
        for row, (n_, sz, yb, col) in enumerate(((7, 0.34, 0.8, "#1d4a35"), (6, 0.42, 0.88, "#256a45"))):
            for i in range(n_):
                x = bw * (i + 0.5 + 0.3 * (row % 2)) / n_
                hh_ = bh * sz
                d.rect((x - 6 * U, bh * yb - hh_ * 0.2, x + 6 * U, bh * yb), "#4a3322")
                for k in range(3):
                    wd_ = hh_ * (0.34 - k * 0.07)
                    y1 = bh * yb - hh_ * (0.1 + k * 0.28)
                    d.poly([(x, y1 - hh_ * 0.4), (x + wd_, y1), (x - wd_, y1)], col, True)
        ground = bh * 0.9
    elif kind == "roof":
        bgfill("")
        if not outl:
            _grad(p, bw, ground, d.col("#f08f5c"), d.col("#4a4a8a"))
        d.ell((bw * 0.62, bh * 0.2, bw * 0.62 + 90 * U, bh * 0.2 + 90 * U), "#ffd98a", True)
        for x, h, w in [(0.0, .26, .16), (.14, .38, .13), (.3, .22, .15), (.48, .34, .12), (.6, .2, .16), (.78, .4, .22)]:
            d.rect((bw * x, bh * (0.7 - h), bw * (x + w), bh * 0.72), "#34305e")
        floor(bh * 0.72, "#6a6f80")
        d.rect((0, bh * 0.72, bw, bh * 0.76), "#8d93a2") if not outl else None
        d.rect((bw * 0.7, bh * 0.5, bw * 0.9, bh * 0.72), "#9b6a44", 4, True)
        d.ln([(bw * 0.1, bh * 0.72), (bw * 0.1, bh * 0.4)], 5 * U, "#4a5062")
        d.ln([(bw * 0.04, bh * 0.5), (bw * 0.16, bh * 0.5)], 4 * U, "#4a5062")
        ground = bh * 0.9
    elif kind == "basement":
        bgfill("#8a6a55")
        if not outl:
            for r_ in range(10):
                for c_ in range(8):
                    off = (r_ % 2) * 0.5
                    x0 = bw * ((c_ + off) / 7.5 - 0.03)
                    y0 = bh * r_ * 0.086
                    d.rect((x0 + 2, y0 + 2, x0 + bw / 7.5 - 2, y0 + bh * 0.086 - 2), "#a07860" if (r_ + c_) % 3 else "#92705a")
        else:
            for r_ in range(10):
                p.ln([(0, bh * r_ * 0.086), (bw, bh * r_ * 0.086)], d.ink, 1.2 * U)
        floor(ground, "#5a5f6e")
        d.ln([(0, bh * 0.2), (bw, bh * 0.2)], 14 * U, "#6a7a8a")
        d.ln([(0, bh * 0.28), (bw, bh * 0.28)], 9 * U, "#c0392b")
        d.rect((bw * 0.62, ground - bh * 0.42, bw * 0.92, ground), "#6a7a8a", 8, True)
        d.ell((bw * 0.7, ground - bh * 0.33, bw * 0.84, ground - bh * 0.33 + bw * 0.14), "#e8e2cc", True)
        d.ln([(bw * 0.77, ground - bh * 0.26), (bw * 0.8, ground - bh * 0.31)], 4 * U, "#c0392b", True)
        d.glow(bw * 0.3, bh * 0.14, 80 * U)
        d.ln([(bw * 0.3, 0), (bw * 0.3, bh * 0.11)], 3 * U, "#333333")
        d.ell((bw * 0.3 - 10 * U, bh * 0.11, bw * 0.3 + 10 * U, bh * 0.11 + 22 * U), "#fff2b0", True)
        ground = bh * 0.86
    elif kind == "bedroom":
        bgfill("#2a3150")
        floor(ground, "#3a2c24")
        d.rect((bw * 0.58, bh * 0.1, bw * 0.92, bh * 0.42), "#1a2038", 4)
        d.ell((bw * 0.78, bh * 0.14, bw * 0.78 + 40 * U, bh * 0.14 + 40 * U), "#f5ecc0", True)
        d.rect((bw * 0.04, ground - bh * 0.2, bw * 0.5, ground - bh * 0.03), "#2f4a8a", 8, True)
        d.rect((bw * 0.04, ground - bh * 0.27, bw * 0.16, ground - bh * 0.18), "#e8e2d0", 10)
        d.ell((bw * 0.05, ground - bh * 0.3, bw * 0.12, ground - bh * 0.2), "#f3e0c9", True)
        d.rect((bw * 0.62, ground - bh * 0.5, bw * 0.84, ground), "#6a4a30", 4)
        d.ln([(bw * 0.73, ground - bh * 0.5), (bw * 0.73, ground)], 3 * U, "#3a2a1c")
        d.rect((bw * 0.52, ground - bh * 0.1, bw * 0.6, ground), "#4a3a2c", 3)
        d.rect((bw * 0.525, ground - bh * 0.16, bw * 0.595, ground - bh * 0.1), "#201010", 2)
        p.tx((bw * 0.56, ground - bh * 0.13), "3:33", 12 * U, "#ff3a2a" if not outl else d.ink, "mm")
    elif kind == "hallway":
        bgfill("#3a4054")
        d.poly([(0, 0), (bw * 0.28, bh * 0.22), (bw * 0.28, bh * 0.78), (0, bh)], "#4a5068")
        d.poly([(bw, 0), (bw * 0.72, bh * 0.22), (bw * 0.72, bh * 0.78), (bw, bh)], "#4a5068")
        d.poly([(0, 0), (bw, 0), (bw * 0.72, bh * 0.22), (bw * 0.28, bh * 0.22)], "#2a2f40")
        d.poly([(0, bh), (bw * 0.28, bh * 0.78), (bw * 0.72, bh * 0.78), (bw, bh)], "#5a3a30")
        d.rect((bw * 0.3, bh * 0.24, bw * 0.7, bh * 0.76), "#f3e6b0", 0, True)
        for side in (0, 1):
            for k in range(3):
                u0, u1 = k / 3.4, (k + 0.8) / 3.4
                def X(u, side=side):
                    return bw * 0.28 * u if side == 0 else bw - bw * 0.28 * u
                top = lambda u: bh * (0.1 + 0.12 * u) + bh * 0.12
                bot = lambda u: bh * (0.9 - 0.12 * u)
                d.poly([(X(u0), top(u0)), (X(u1), top(u1)), (X(u1), bot(u1)), (X(u0), bot(u0))], "#7a4a2a", True)
        ground = bh * 0.92
    elif kind == "metro":
        bgfill("#10121a")
        for i in range(9):
            r_ = (1 - i / 9.0)
            d.ell((bw * 0.5 - bw * 0.62 * r_, bh * 0.45 - bh * 0.5 * r_, bw * 0.5 + bw * 0.62 * r_, bh * 0.45 + bh * 0.5 * r_),
                  _mix("#1c2030", "#0a0c12", i / 9.0))
        d.glow(bw * 0.5, bh * 0.45, 60 * U, "#e8f0ff", 90)
        d.ln([(bw * 0.12, bh), (bw * 0.46, bh * 0.5)], 5 * U, "#8a90a0")
        d.ln([(bw * 0.88, bh), (bw * 0.54, bh * 0.5)], 5 * U, "#8a90a0")
        for k in range(6):
            t = k / 6.0
            y = bh * (0.55 + 0.45 * t * t)
            d.ln([(bw * (0.44 - 0.4 * t * t), y), (bw * (0.56 + 0.4 * t * t), y)], 3 * U, "#4a3a2c")
        ground = bh * 0.92
    elif kind == "farm":
        bgfill("")
        if not outl:
            _grad(p, bw, ground, d.col("#aab59a"), d.col("#dcd8a8"))
        d.ell((bw * 0.1, bh * 0.08, bw * 0.1 + 60 * U, bh * 0.08 + 60 * U), "#f7f1c8", True)
        floor(ground, "#8a9455")
        d.rect((bw * 0.55, ground - bh * 0.42, bw * 0.97, ground), "#9b2f2a", 3)
        d.poly([(bw * 0.52, ground - bh * 0.42), (bw * 0.76, ground - bh * 0.58), (bw * 1.0, ground - bh * 0.42)], "#5a1f1c")
        d.rect((bw * 0.68, ground - bh * 0.24, bw * 0.84, ground), "#7a2420", 2, True)
        d.ln([(bw * 0.68, ground - bh * 0.24), (bw * 0.84, ground)], 3 * U, "#f1e6d0")
        d.ln([(bw * 0.84, ground - bh * 0.24), (bw * 0.68, ground)], 3 * U, "#f1e6d0")
        for k in range(8):
            x = bw * (0.02 + k * 0.065)
            d.rect((x, ground - bh * 0.09, x + 5 * U, ground), "#6a5a3a")
        d.ln([(0, ground - bh * 0.07), (bw * 0.52, ground - bh * 0.07)], 3 * U, "#6a5a3a")
        for tx_ in (0.08, 0.2, 0.3):
            d.poly([(bw * tx_, ground - bh * 0.3), (bw * tx_ + 22 * U, ground - bh * 0.06), (bw * tx_ - 22 * U, ground - bh * 0.06)], "#3f6a3f", True)
    elif kind == "bunker":
        bgfill("#3d434e")
        floor(ground, "#2a2e36")
        cx_, cy_, R_ = bw * 0.5, bh * 0.42, bw * 0.3
        d.ell((cx_ - R_, cy_ - R_, cx_ + R_, cy_ + R_), "#8a90a0")
        d.ell((cx_ - R_ * 0.8, cy_ - R_ * 0.8, cx_ + R_ * 0.8, cy_ + R_ * 0.8), "#6a707e")
        for k in range(8):
            a_ = k * math.pi / 4
            d.ln([(cx_ + math.cos(a_) * R_ * 0.9, cy_ + math.sin(a_) * R_ * 0.9)] * 1 + [(cx_ + math.cos(a_) * R_ * 0.98, cy_ + math.sin(a_) * R_ * 0.98)], 8 * U, "#c0c4cc")
        d.ln([(cx_ - R_ * 0.5, cy_), (cx_ + R_ * 0.5, cy_)], 8 * U, "#4a4f5c")
        d.ln([(cx_, cy_ - R_ * 0.5), (cx_, cy_ + R_ * 0.5)], 8 * U, "#4a4f5c")
        d.ell((cx_ - 9 * U, bh * 0.06 - 9 * U, cx_ + 9 * U, bh * 0.06 + 9 * U), "#e5483b", True)
        d.glow(cx_, bh * 0.06, 40 * U, "#ff4a3a", 60)
        d.ln([(0, bh * 0.15), (bw * 0.18, bh * 0.15)], 8 * U, "#6a7a8a")
    elif kind == "crane":
        bgfill("")
        if not outl:
            _grad(p, bw, bh, d.col("#10152a"), d.col("#2a2f4a"))
        mx = bw * 0.38
        d.rect((mx - 14 * U, bh * 0.1, mx + 14 * U, ground), "#2a2d3a", 0)
        for k in range(14):
            y = bh * 0.1 + k * (ground - bh * 0.1) / 14
            d.ln([(mx - 14 * U, y), (mx + 14 * U, y + (ground - bh * 0.1) / 14)], 3 * U, "#e0b020")
            d.ln([(mx + 14 * U, y), (mx - 14 * U, y + (ground - bh * 0.1) / 14)], 3 * U, "#e0b020")
        d.rect((mx - 8 * U, bh * 0.1, bw * 0.97, bh * 0.14), "#e0b020", 0)
        d.rect((mx - 70 * U, bh * 0.1, mx - 12 * U, bh * 0.17), "#6a6f7c", 0)
        d.rect((mx + 10 * U, bh * 0.14, mx + 50 * U, bh * 0.22), "#e8a020", 3)
        d.ln([(bw * 0.8, bh * 0.14), (bw * 0.8, bh * 0.42)], 2 * U, "#aaaaaa")
        d.rect((bw * 0.77, bh * 0.42, bw * 0.83, bh * 0.46), "#e0b020", 2)
        floor(ground, "#15182a")
        for k in range(18):
            d.rect((bw * (0.02 + k * 0.055), ground - 8 * U - (k * 7 % 22) * U, bw * (0.02 + k * 0.055) + 6 * U, ground), "#f3c35a", 0, True)
        ground = bh * 0.9
    else:  # room
        bgfill("#e8c9a0")
        floor(ground, "#8b5a3c")
        d.rect((bw * 0.55, bh * 0.12, bw * 0.9, bh * 0.45), "#f1e6c9", 4)
        d.rect((bw * 0.575, bh * 0.14, bw * 0.875, bh * 0.43), "#6fa8dc", 3, True)
        d.ln([(bw * 0.725, bh * 0.14), (bw * 0.725, bh * 0.43)], 4 * U, "#f1e6c9")
        d.rect((bw * 0.06, ground - bh * 0.17, bw * 0.46, ground - bh * 0.04), "#c0392b", 8, True)
        d.rect((bw * 0.06, ground - bh * 0.22, bw * 0.2, ground - bh * 0.15), "#f1e6c9", 10)
        d.ln([(bw * 0.06, ground - 4 * U), (bw * 0.06, ground + 14 * U)], 5 * U, "#4a3322")
        d.ln([(bw * 0.46, ground - 4 * U), (bw * 0.46, ground + 14 * U)], 5 * U, "#4a3322")
        d.glow(bw * 0.12, ground - bh * 0.42, 70 * U)
        d.rect((bw * 0.11, ground - bh * 0.4, bw * 0.13, ground - bh * 0.23), "#4a3322")
    return p.done(), ground


def stairs_pos(bx, by, bw, bh, step):
    """Где стоит герой на ступени step (0..7): центр по x и y земли."""
    return bx + bw * (0.04 + 0.115 * step + 0.0575), by + bh * (0.88 - 0.085 * step)


def vis_scene(box, v, dur, U, T):
    bx, by, bw, bh = box
    kind = str(v.get("value", "room")).strip().lower()
    for k, nm in INFO_SETTINGS.items():
        if kind == nm.lower() or kind.startswith(k):
            kind = k
    if kind not in INFO_SETTINGS:
        kind = "room"
    fxl = v.get("_fx") or []
    dyn_door = kind == "door"
    newlook = T.get("style", "night") != "night" or kind in ("store", "aisle", "street", "parking", "forest", "roof", "basement",
                                                              "bedroom", "hallway", "metro", "farm", "bunker", "crane")
    if newlook:
        layer, ground = _env_layer(kind, bw, bh, U, T, dyn_door)
    else:
        layer, ground = _setting_layer(kind, bw, bh, U, T, dyn_door)
    mask = Pen(bw, bh)
    mask.rr((0, 0, bw, bh), 18 * U, fill=(255, 255, 255, 255))
    a = mask.done().getchannel("A")
    layer.putalpha(ImageChops.multiply(layer.getchannel("A"), a))
    if T.get("gray"):
        al_ = layer.getchannel("A")
        layer = ImageOps.grayscale(layer.convert("RGB")).convert("RGBA")
        layer.putalpha(al_)
    sp = [Sprite(layer, bx, by, 0, "fade", 0.5)]
    if dyn_door:
        ds, dxo, dyo = door_dyn(bw, bh, U, T, fxl)
        ds.x, ds.y = bx + dxo, by + dyo
        sp.append(ds)
    its_ = [str(x) for x in (v.get("items") or ["hero"])]
    no_chars = bool(its_) and all(x.strip().lower() in ("none", "-", "нет", "пусто") for x in its_)
    roles = [role_of(x) for x in its_][:3] or ["hero"]
    roles = [r if i else ("hero" if r in ("hero",) else r) for i, r in enumerate(roles)]
    if no_chars:
        roles = []
    fh = bh * (0.5 if kind != "stairs" else 0.3)
    n = len(roles)
    if T.get("fig", "block") in ("face", "stick"):
        pose = v.get("pose") if v.get("pose") in INFO_POSES else infer_pose(v.get("_narr"))
        fh = bh * (0.56 if kind != "stairs" else 0.34)
        for i, r in enumerate(roles):
            ps = pose if i == 0 else ("scared" if pose == "scared" else "idle")
            probe = char_img(fh, r, T, "idle", 0.0)
            ch_, cw_ = probe.height, probe.width
            if kind == "stairs" or ground is None:
                cxs, gy = stairs_pos(bx, by, bw, bh, 1 + 3 * i)
                x, y = cxs - cw_ / 2, gy - ch_ + 4
            else:
                x = bx + bw * (0.1 + i * 0.16) if kind == "door" else bx + bw * (0.12 + 0.55 * i / max(n, 1) + (0.15 if n == 1 else 0.0))
                y = by + ground - ch_ + 4
            path = None
            if ps in ("walk", "run") and i == 0:
                span = bw * (0.34 if ps == "walk" else 0.5)
                x = bx + bw * 0.04
                path = (lambda lt, span=span, d_=dur: (int(_ease(lt / max(d_ * 0.92, 1.0)) * span), 0))
            csp = char_sprite(fh, r, T, ps, 0.4 + i * 0.35, x, y, flip=bool(i % 2), phase=i * 0.7, path=path)
            sp.append(csp)
        if v.get("title"):
            tg = tag_sprite(str(v["title"]).upper()[:34], bw, bh, U * 0.75, T)
            sp.append(Sprite(tg, bx + int((bw - tg.width) / 2), by + int(bh * 0.04), 0.8, "fall", 0.45))
        return sp
    for i, r in enumerate(roles):
        fg = fig_sprite(fh, r, T)
        if kind == "stairs":
            x = bx + bw * 0.5 - fg.width / 2
            y = by + bh * (0.62 - 0.3 * i)
        elif kind == "door":
            x = bx + bw * (0.1 + i * 0.16)
            y = by + ground - fg.height
        else:
            x = bx + bw * (0.12 + 0.55 * i / max(n, 1) + (0.15 if n == 1 else 0.0))
            y = by + ground - fg.height + 2
        sp.append(Sprite(fg, int(x), int(y), 0.4 + i * 0.35, "rise", 0.5))
    if v.get("title"):
        tg = tag_sprite(str(v["title"]).upper()[:34], bw, bh, U * 0.75, T)
        sp.append(Sprite(tg, bx + int((bw - tg.width) / 2), by + int(bh * 0.04), 0.8, "fall", 0.45))
    return sp


def vis_chart(box, v, dur, U, T):
    bx, by, bw, bh = box
    vals = [x for x in (_num(s) for s in re.split(r"[,;\s]+", " ".join(str(i) for i in v.get("items", [])))) if x is not None][:14]
    if len(vals) < 2:
        vals = [1, 2, 2.5, 4, 6, 9]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    cw, chh = int(bw * 0.9), int(bh * 0.78)
    p = Pen(cw, chh)
    for i in range(5):
        y = chh * (0.06 + i * 0.22)
        p.ln([(0, y), (cw, y)], _mix(T["bg"], T["line"], 0.18), 1.5 * U)
    pts = [(cw * (0.04 + 0.92 * i / (len(vals) - 1)), chh * (0.92 - 0.8 * (x - lo) / span)) for i, x in enumerate(vals)]
    p.ln(pts, T["blue"], 7 * U)
    base = p.done()
    q = Pen(cw, chh)
    ex, ey = pts[-1]
    q.el((ex - 13 * U, ey - 13 * U, ex + 13 * U, ey + 13 * U), fill=T["gold"], outline="#05070c", w=3 * U)
    lab = str(v.get("value") or vals[-1])
    q.tx((min(ex, cw - 40 * U) - 8 * U, max(ey - 62 * U, 4 * U)), lab[:12], 34 * U, T["gold"], "ma", stroke=2 * U, sfill="#05070c")
    sp = [Sprite(base, bx + (bw - cw) // 2, by + int(bh * 0.1), 0.2, "wipe", min(2.2, dur * 0.6)),
          Sprite(q.done(), bx + (bw - cw) // 2, by + int(bh * 0.1), min(2.4, dur * 0.62), "pop", 0.4)]
    if v.get("title"):
        t = Pen(bw, int(44 * U))
        t.tx((bw / 2, 22 * U), str(v["title"]).upper()[:40], 26 * U, T["dim"], "mm", heavy=False)
        sp.append(Sprite(t.done(), bx, by, 0.1, "fade", 0.4))
    return sp


def vis_dots(box, v, dur, U, T):
    bx, by, bw, bh = box
    n = int(min(max(_num(v.get("value"), 10), 2), 40))
    cols = 1 if n <= 12 else 2
    rows = math.ceil(n / cols)
    ds = min(bh * 0.84 / rows, 54 * U)
    cache = {}
    pw = int(bw * 0.5)
    ph = int(ds * rows + 10)
    cx0 = bw * 0.55

    def dyn(lt):
        k = min(n, int(n * min(1.0, lt / max(1.0, dur * 0.72))) + 1)
        if k not in cache:
            p = Pen(bw, ph)
            for i in range(n):
                c, r = i % cols, i // cols
                x = cx0 + (c - (cols - 1) / 2) * ds * 1.6 + (ds * 0.5 if r % 2 else -ds * 0.5)
                y = ph - ds * (r + 0.7)
                lit = i < k
                p.el((x - ds * 0.24, y - ds * 0.24, x + ds * 0.24, y + ds * 0.24),
                     fill=T["gold"] if lit else _mix(T["bg"], T["line"], 0.18))
            p.tx((bw * 0.04, 6 * U), str(min(k, n)), 74 * U, T["gold"], "la", stroke=3 * U, sfill="#05070c")
            p.tx((bw * 0.04 + 6 * U, 96 * U), str(v.get("title") or "").upper()[:16], 22 * U, T["dim"], "la", heavy=False)
            cache[k] = p.done()
        return cache[k]
    return [Sprite(None, bx, by + int((bh - ph) / 2), 0.1, "none", 0.01, dyn=dyn)]


def vis_text(box, v, dur, U, T):
    bx, by, bw, bh = box
    txt = str(v.get("title") or v.get("value") or "").upper()
    size = 70 * U
    ls = wrap_lines(txt, size, bw * 0.9, True, 4)
    while len(ls) > 3 and size > 30 * U:
        size *= 0.86
        ls = wrap_lines(txt, size, bw * 0.9, True, 4)
    p = Pen(bw, int(len(ls) * size * 1.2 + 60 * U))
    for i, l_ in enumerate(ls):
        p.tx((bw / 2, 20 * U + i * size * 1.2), l_, size, "#ffffff", "ma", stroke=4 * U, sfill="#05070c")
    p.rr((bw * 0.42, p.h - 30 * U, bw * 0.58, p.h - 24 * U), 3, fill=T["gold"])
    return [Sprite(p.done(), bx, by + int((bh - p.h) / 2), 0.2, "rise", 0.5)]


def vis_outro(box, v, dur, U, T):
    bx, by, bw, bh = box
    p = Pen(bw, int(bh * 0.7))
    p.tx((bw / 2, 20 * U), str(v.get("title") or "").upper()[:30], 24 * U, T["dim"], "ma", heavy=False)
    ls = []
    for it in (v.get("items") or [])[:3]:
        ls += wrap_lines(str(it).upper(), 56 * U, bw * 0.9, True, 2)
    for i, l_ in enumerate(ls[:5]):
        p.tx((bw / 2, 120 * U + i * 68 * U), l_, 56 * U, "#ffffff" if i else T["gold"], "ma", stroke=3 * U, sfill="#05070c")
    return [Sprite(p.done(), bx, by + int(bh * 0.1), 0.2, "rise", 0.6)]


# ---------------------------------------------------------------- рисунки фигурами (ИИ рисует так же)
EXTRA_COLORS = {"white": "#ffffff", "black": "#05070c", "gray": "#8a8f9c", "lgray": "#c9cdd6",
                "dgray": "#4a5062", "brown": "#6b4a2f", "wood": "#8a5a34", "yellow": "#f5e6a0",
                "sky": "#9fc4e8", "night": "#0b1020", "dark": "#06080e", "olive": "#667a3f",
                "navy": "#2e3f66", "purple": "#7b55a8", "pink": "#d9758a", "cream": "#efe3c4"}
SHAPE_KINDS_OK = ("rect", "circle", "ellipse", "poly", "line", "pie", "text")
SHAPE_ANIMS = ("fade", "rise", "pop", "wipe", "fall", "slide_l", "slide_r", "flicker", "shake", "blink", "none")


def shape_color(c, T):
    if c in (None, "", "none"):
        return None
    c = str(c)
    if c.startswith("#"):
        return c if len(c) in (7, 9) else None
    return T.get(c) or EXTRA_COLORS.get(c.lower()) or None


def _fnum(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d


def sanitize_shapes(shapes):
    out = []
    for s in (shapes or [])[:60]:
        if not isinstance(s, dict) or s.get("k") not in SHAPE_KINDS_OK:
            continue
        n = {"k": s["k"]}
        for key in ("x", "y", "w", "h", "r", "s", "ow", "a0", "a1"):
            if key in s:
                n[key] = max(-30.0, min(_fnum(s[key]), 160.0))
        for key in ("c", "o", "t", "a"):
            if key in s and s[key] is not None:
                n[key] = str(s[key])[:40]
        if "d" in s:
            n["d"] = int(max(0, min(_fnum(s["d"]), 9)))
        if "pts" in s and isinstance(s["pts"], list):
            pts = []
            for q in s["pts"][:30]:
                if isinstance(q, (list, tuple)) and len(q) >= 2:
                    pts.append([max(-30.0, min(_fnum(q[0]), 160.0)), max(-30.0, min(_fnum(q[1]), 160.0))])
            n["pts"] = pts
        out.append(n)
    return out


def draw_shapes(p, shapes, ox, oy, size, T, group=None):
    """Рисует фигуры (координаты 0..100) в квадрате size x size с левым верхним углом (ox, oy)."""
    k = size / 100.0
    for s in shapes:
        if group is not None and s.get("d", 0) != group:
            continue
        kind = s.get("k")
        fill, line = shape_color(s.get("c"), T), shape_color(s.get("o"), T)
        ow = _fnum(s.get("ow"), 3) * k
        x, y = ox + _fnum(s.get("x")) * k, oy + _fnum(s.get("y")) * k
        w, h, r = _fnum(s.get("w")) * k, _fnum(s.get("h")) * k, _fnum(s.get("r")) * k
        if T.get("mode", "flat") != "flat":
            if kind in ("rect", "circle", "ellipse", "poly"):
                fill, line, ow2 = _style_shape(s, T, fill, line)
                if ow2:
                    ow = max(ow, size * 0.011)
            elif kind in ("line", "text"):
                cn = str(s.get("c", ""))
                if cn not in ACCENT_NAMES:
                    fill = T["line"]
        if kind == "rect":
            p.rr((x, y, x + w, y + h), r, fill=fill, outline=line, w=ow if line else 0)
        elif kind == "circle":
            p.el((x - r, y - r, x + r, y + r), fill=fill, outline=line, w=ow if line else 0)
        elif kind == "ellipse":
            p.el((x - w / 2, y - h / 2, x + w / 2, y + h / 2), fill=fill, outline=line, w=ow if line else 0)
        elif kind == "poly":
            pts = [(ox + q[0] * k, oy + q[1] * k) for q in s.get("pts", [])]
            if len(pts) >= 3:
                if fill:
                    p.pg(pts, fill)
                if line:
                    p.ln(pts + [pts[0]], line, ow)
        elif kind == "line":
            pts = [(ox + q[0] * k, oy + q[1] * k) for q in s.get("pts", [])]
            if len(pts) >= 2:
                p.ln(pts, fill or line or "#ffffff", max(1.5, _fnum(s.get("w"), 3) * k))
        elif kind == "pie":
            a0, a1 = _fnum(s.get("a0"), 0), _fnum(s.get("a1"), 360)
            p.d.pieslice([(x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS], a0, a1, fill=fill)
        elif kind == "text":
            p.tx((x, y), str(s.get("t", ""))[:24], max(6, _fnum(s.get("s"), 12) * k), fill or "#ffffff", "mm")


def _R(x, y, w, h, c, r=0, o=None, d=0):
    return {"k": "rect", "x": x, "y": y, "w": w, "h": h, "c": c, "r": r, "o": o, "d": d}


def _C(x, y, r, c, o=None, ow=3, d=0):
    return {"k": "circle", "x": x, "y": y, "r": r, "c": c, "o": o, "ow": ow, "d": d}


def _P(pts, c, d=0):
    return {"k": "poly", "pts": [list(q) for q in pts], "c": c, "d": d}


def _L(pts, c, w=3, d=0):
    return {"k": "line", "pts": [list(q) for q in pts], "c": c, "w": w, "d": d}


def _E(x, y, w, h, c, d=0):
    return {"k": "ellipse", "x": x, "y": y, "w": w, "h": h, "c": c, "d": d}


# имя: (ключевые слова, фигуры)
OBJECTS = {
    "candle": (("свеч", "candle", "лампад"),
               [_R(40, 45, 20, 50, "paper", 3), _E(50, 28, 16, 30, "gold"), _C(50, 33, 5, "yellow")]),
    "water": (("вод", "water", "бутыл", "канистр"),
              [_R(32, 28, 36, 64, "white", 8), _R(40, 10, 20, 14, "blue", 3), _R(32, 52, 36, 16, "blue")]),
    "tent": (("палат", "tent", "шатёр", "шатер"),
             [_P([(50, 12), (96, 88), (4, 88)], "orange"), _P([(50, 12), (66, 88), (34, 88)], "#b8661c")]),
    "bed": (("кроват", "bed", "диван", "матрас", "спальн"),
            [_R(6, 48, 88, 28, "brown", 4), _R(8, 38, 26, 20, "paper", 5), _R(10, 76, 6, 16, "brown"),
             _R(84, 76, 6, 16, "brown")]),
    "food": (("еда", "food", "консерв", "запас", "продукт", "тушён", "тушен"),
             [_R(28, 22, 44, 64, "lgray", 6), _R(28, 42, 44, 22, "red"), _E(50, 22, 44, 10, "gray")]),
    "key": (("ключ", "key"),
            [_C(28, 50, 17, None, "gold", 7), _R(42, 46, 50, 8, "gold", 2), _R(78, 54, 7, 14, "gold"),
             _R(64, 54, 7, 10, "gold")]),
    "tool": (("молот", "hammer", "инструмент", "tool", "лом", "топор", "axe"),
             [_R(46, 22, 9, 72, "brown", 3), _R(20, 10, 60, 22, "gray", 4)]),
    "flashlight": (("фонарик", "фонарь", "фонар", "flashlight", "torch"),
                   [_P([(32, 24), (68, 24), (92, 0), (8, 0)], "#f5e6a066"), _R(36, 24, 28, 16, "dgray", 3),
                    _R(40, 40, 20, 54, "gray", 5)]),
    "backpack": (("рюкзак", "backpack", "сумк", "bag"),
                 [_R(22, 22, 56, 70, "#7b6540", 14), _R(30, 56, 40, 26, "#5e4c2f", 6), _R(38, 8, 24, 18, None, 8, "#5e4c2f")]),
    "radio": (("радио", "radio", "рация", "приёмник"),
              [_R(10, 32, 80, 52, "navy", 6), _C(34, 58, 15, "black"), _R(58, 42, 24, 8, "gold", 2),
               _L([(72, 32), (88, 6)], "gray", 3)]),
    "battery": (("батаре", "battery", "заряд", "аккумул"),
                [_R(12, 34, 66, 36, "green", 5), _R(78, 44, 9, 16, "gray", 2),
                 _P([(50, 38), (38, 54), (48, 54), (42, 68), (62, 48), (52, 48)], "white")]),
    "phone": (("телефон", "phone", "смартфон", "связь", "сигнал"),
              [_R(30, 8, 40, 84, "#20263a", 8, "line"), _R(35, 18, 30, 56, "sky", 2), _C(50, 84, 3, "line")]),
    "clock": (("час", "clock", "время", "таймер", "минут"),
              [_C(50, 50, 40, "paper", "line", 4), _L([(50, 50), (50, 22)], "black", 5),
               _L([(50, 50), (70, 60)], "black", 5)]),
    "lift": (("лифт", "elevator", "lift"),
             [_R(14, 10, 72, 84, "gray", 4), _R(21, 18, 27, 74, "lgray"), _R(52, 18, 27, 74, "lgray"),
              _P([(50, 2), (57, 9), (43, 9)], "gold")]),
    "door": (("двер", "door", "вход"),
             [_R(26, 8, 48, 86, "brown", 3), _R(33, 16, 34, 34, None, 3, "#4a321f"),
              _R(33, 56, 34, 30, None, 3, "#4a321f"), _C(66, 54, 4, "gold")]),
    "car": (("машин", "car", "авто", "джип", "внедорожник", "land"),
            [_R(6, 48, 88, 28, "blue", 9), _P([(24, 50), (34, 28), (66, 28), (78, 50)], "sky"),
             _C(26, 78, 11, "black"), _C(74, 78, 11, "black")]),
    "house": (("дом", "house", "здание", "квартир", "жилье"),
              [_R(18, 44, 64, 48, "paper"), _P([(8, 46), (50, 10), (92, 46)], "red"), _R(43, 62, 16, 30, "brown"),
               _R(26, 54, 12, 12, "sky")]),
    "tree": (("дерев", "tree", "лес", "ёлк", "елк"),
             [_R(44, 56, 12, 38, "brown"), _P([(50, 4), (86, 60), (14, 60)], "green"),
              _P([(50, 26), (80, 74), (20, 74)], "#2e8a58")]),
    "fire": (("огонь", "fire", "костёр", "костер", "пламя", "пожар"),
             [_P([(50, 6), (80, 48), (68, 92), (32, 92), (20, 48)], "orange"),
              _P([(50, 36), (66, 66), (58, 92), (42, 92), (34, 66)], "gold")]),
    "snow": (("снег", "snow", "мороз", "холод", "лёд", "лед", "cold"),
             [_L([(50, 6), (50, 94)], "white", 5), _L([(12, 28), (88, 72)], "white", 5),
              _L([(12, 72), (88, 28)], "white", 5)]),
    "map": (("карт", "map", "маршрут", "путь", "план эвак"),
            [_R(8, 18, 84, 64, "paper", 3), _L([(22, 66), (40, 42), (58, 58), (78, 30)], "red", 4),
             _C(78, 30, 6, "red")]),
    "rope": (("верёв", "верев", "rope", "трос", "канат"),
             [_C(50, 50, 34, None, "#b89a5a", 9), _C(50, 50, 16, None, "#b89a5a", 7)]),
    "blanket": (("одеял", "blanket", "плед", "куртк", "одежд"),
                [_R(8, 28, 84, 48, "#9b4a4a", 5), _L([(8, 44), (92, 44)], "#c26a6a", 4),
                 _L([(8, 60), (92, 60)], "#c26a6a", 4)]),
    "lamp": (("лампа", "lamp", "свет", "лампочк", "light"),
             [_P([(30, 14), (70, 14), (84, 50), (16, 50)], "paper"), _R(47, 50, 6, 34, "gray"),
              _R(30, 84, 40, 8, "gray", 3)]),
    "medkit": (("аптеч", "medkit", "лекарств", "бинт", "медиц"),
               [_R(12, 26, 76, 58, "white", 7), _R(44, 36, 12, 38, "red"), _R(31, 49, 38, 12, "red")]),
    "knife": (("нож", "knife"),
              [_P([(46, 6), (60, 6), (60, 62), (46, 70)], "lgray"), _R(44, 66, 18, 28, "brown", 3)]),
    "matches": (("спичк", "match", "зажигал"),
                [_R(14, 60, 72, 28, "#d9a86a", 3), _L([(32, 60), (32, 24)], "paper", 6), _C(32, 20, 7, "red"),
                 _L([(52, 60), (56, 26)], "paper", 6), _C(57, 22, 7, "red")]),
    "thermo": (("термометр", "thermo", "температур", "градус"),
               [_R(42, 6, 16, 64, "white", 8), _C(50, 78, 16, "red"), _R(46, 26, 8, 50, "red")]),
    "sun": (("солнц", "sun", "рассвет", "закат"),
            [_C(50, 50, 22, "gold")] + [_L([(50 + 30 * math.cos(a * math.pi / 4), 50 + 30 * math.sin(a * math.pi / 4)),
                                            (50 + 42 * math.cos(a * math.pi / 4), 50 + 42 * math.sin(a * math.pi / 4))], "gold", 5)
                                        for a in range(8)]),
    "moon": (("луна", "moon", "ночь", "night"),
             [_C(50, 50, 36, "#e8e3c8"), _C(66, 42, 30, "night")]),
    "lock": (("замок", "lock", "запер", "засов"),
             [_C(50, 40, 20, None, "lgray", 8), _R(22, 44, 56, 46, "gold", 6), _C(50, 66, 6, "black")]),
    "bell": (("колокол", "bell", "звонок", "сирен", "тревог", "alarm"),
             [_P([(50, 8), (78, 74), (22, 74)], "gold"), _C(50, 82, 8, "gold")]),
    "stairs": (("лестниц", "stairs", "ступен", "подъём", "подъем"),
               [_R(8, 76, 26, 16, "gray"), _R(32, 60, 26, 32, "gray"), _R(56, 44, 26, 48, "gray"),
                _R(80, 28, 14, 64, "gray")]),
    "box": (("короб", "box", "ящик", "посылк", "груз"),
            [_R(14, 28, 72, 60, "#8a6a44", 3), _R(14, 28, 72, 12, "#a68458"), _R(44, 28, 12, 60, "#c9b27a")]),
    "drop": (("капл", "drop", "слёз"),
             [_P([(50, 6), (78, 56), (50, 94), (22, 56)], "blue")]),
    "person": (("человек", "person", "герой", "мужчин", "man", "люди", "жител"),
               [_C(50, 20, 14, "skin"), _R(32, 36, 36, 36, "navy", 9), _R(34, 70, 14, 24, "#1c2540"),
                _R(52, 70, 14, 24, "#1c2540")]),
    "heart": (("сердц", "heart", "пульс", "сердцебиен"),
              [_C(36, 38, 20, "red"), _C(64, 38, 20, "red"), _P([(18, 46), (82, 46), (50, 90)], "red")]),
    "skull": (("череп", "skull", "смерть", "опасн", "danger"),
              [_C(50, 42, 30, "paper"), _R(34, 66, 32, 22, "paper", 4), _C(38, 44, 7, "black"), _C(62, 44, 7, "black")]),
    "arrow": (("стрел", "arrow", "направлен"),
              [_R(10, 42, 54, 16, "gold", 2), _P([(60, 20), (92, 50), (60, 80)], "gold")]),
}


OBJECTS.update({
    "generator": (("генератор", "generator", "движок"),
                  [_R(12, 38, 76, 42, "#d9822b", 6), _R(18, 26, 64, 14, "dgray", 4), _R(24, 44, 22, 14, "black", 2),
                   _C(66, 52, 8, "lgray"), _R(8, 80, 84, 6, "dgray", 2), _C(24, 90, 6, "black"), _C(76, 90, 6, "black")]),
    "bucket": (("ведр", "bucket", "ведёрк"),
               [_P([(22, 30), (78, 30), (70, 88), (30, 88)], "gray"), _R(20, 26, 60, 8, "lgray", 3),
                _L([(24, 30), (50, 8), (76, 30)], "dgray", 3)]),
    "bathtub": (("ванн", "bath", "bathtub"),
                [_R(6, 44, 88, 34, "white", 14), _R(10, 50, 80, 10, "blue", 3), _R(18, 78, 6, 12, "gray"),
                 _R(76, 78, 6, 12, "gray"), _L([(80, 44), (80, 18), (64, 18)], "gray", 5)]),
    "pot": (("кастрюл", "pot", "посуд", "сковород"),
            [_R(18, 40, 64, 40, "gray", 6), _R(10, 44, 10, 6, "dgray"), _R(80, 44, 10, 6, "dgray"),
             _R(16, 34, 68, 8, "lgray", 3), _R(44, 26, 12, 8, "dgray", 3)]),
    "fuel": (("бензин", "топлив", "бак", "fuel", "gas", "солярк"),
             [_R(26, 28, 48, 60, "red", 6), _R(34, 12, 18, 18, "red", 3), _R(58, 34, 10, 14, "yellow", 2),
              _R(34, 52, 32, 14, "#c0392b", 2)]),
})


def find_object(word, icons=None):
    """Слово -> фигуры значка: сначала свои рисунки ИИ, потом встроенные по ключевым словам."""
    w = str(word).strip().lower()
    if icons and w in icons:
        return icons[w]
    if icons:
        for k, v in icons.items():
            if k and (k in w or w in k):
                return v
    best, score = None, 0
    for _n, (kws, shp) in OBJECTS.items():
        for kw in kws:
            if kw in w and len(kw) > score:
                best, score = shp, len(kw)
    return best


def object_img(word, s, T, icons=None):
    shp = find_object(word, icons)
    if shp is None:
        return None
    p = Pen(int(s), int(s))
    draw_shapes(p, shp, 0, 0, s, T)
    return p.done()


def split_words(items):
    out = []
    for it in items or []:
        out += [x.strip() for x in re.split(r"[,;\n]", str(it)) if x.strip()]
    return out


def vis_objects(box, v, dur, U, T):
    bx, by, bw, bh = box
    words = split_words(v.get("items"))[:9]
    icons = v.get("_icons")
    n = len(words)
    if not n:
        return []
    cols = 1 if n == 1 else 2 if n <= 4 else 3
    rows = math.ceil(n / cols)
    cw, ch = bw / cols, min(bh * 0.92 / rows, bw / cols * 1.15)
    isz = int(min(cw * 0.72, ch * 0.7))
    sp = []
    times = _reveal(n, dur)
    y0 = by + (bh * 0.92 - ch * rows) / 2
    for i, wd in enumerate(words):
        crossed = wd.startswith("!")
        wd = wd.lstrip("!").strip() or "?"
        c_, r_ = i % cols, i // cols
        cx, cy = bx + cw * (c_ + 0.5), y0 + ch * r_
        pnl = Pen(int(cw * 0.92), int(ch * 0.94))
        pnl.rr((0, 0, pnl.w, pnl.h), 14 * U, fill=_hex(T["panel"], 200), outline=_mix(T["panel"], T["line"], 0.35), w=2 * U)
        sp.append(Sprite(pnl.done(), int(cx - cw * 0.46), int(cy), times[i], "fade", 0.35))
        img = object_img(wd, isz, T, icons)
        if img is None:
            gp = Pen(isz, isz)
            gp.rr((isz * 0.2, isz * 0.2, isz * 0.8, isz * 0.8), 8, fill="#7c8296")
            gp.tx((isz / 2, isz / 2), "?", isz * 0.4, "#ffffff", "mm")
            img = gp.done()
        sp.append(Sprite(img, int(cx - isz / 2), int(cy + ch * 0.07), times[i] + 0.1, "pop", 0.4))
        if crossed:
            xp = Pen(isz, isz)
            xp.ln([(isz * 0.12, isz * 0.12), (isz * 0.88, isz * 0.88)], T["red"], isz * 0.1)
            xp.ln([(isz * 0.88, isz * 0.12), (isz * 0.12, isz * 0.88)], T["red"], isz * 0.1)
            sp.append(Sprite(xp.done(), int(cx - isz / 2), int(cy + ch * 0.07), times[i] + 0.8, "pop", 0.3))
        lp = Pen(int(cw * 0.9), int(30 * U))
        lp.tx((lp.w / 2, 14 * U), wd.upper()[:16], min(22 * U, cw * 0.9 / max(len(wd), 6) * 1.9), T["line"], "mm", heavy=False)
        sp.append(Sprite(lp.done(), int(cx - cw * 0.45), int(cy + ch * 0.07 + isz + 2), times[i] + 0.2, "fade", 0.3))
    if v.get("title"):
        t = Pen(bw, int(44 * U))
        t.tx((bw / 2, 22 * U), str(v["title"]).upper()[:40], 26 * U, T["dim"], "mm", heavy=False)
        sp.append(Sprite(t.done(), bx, by + int(bh * 0.92), 0.1, "fade", 0.4))
    return sp


def vis_custom(box, v, dur, U, T):
    bx, by, bw, bh = box
    shapes = sanitize_shapes(v.get("shapes"))
    if not shapes:
        return vis_text(box, {"title": v.get("title") or ""}, dur, U, T)
    size = int(min(bw, bh * 0.95))
    ox, oy = bx + (bw - size) // 2, by + int((bh * 0.95 - size) / 2)
    groups = sorted({s.get("d", 0) for s in shapes})
    times = _reveal(len(groups), dur, 0.1)
    sp = []
    for gi, g in enumerate(groups):
        p = Pen(size, size)
        draw_shapes(p, shapes, 0, 0, size, T, g)
        anim = next((s.get("a") for s in shapes if s.get("d", 0) == g and s.get("a")), None)
        anim = anim if anim in SHAPE_ANIMS else ("fade" if gi == 0 else "rise")
        sp.append(Sprite(p.done(), ox, oy, times[gi], anim, 0.5))
    if v.get("title"):
        t = Pen(bw, int(44 * U))
        t.tx((bw / 2, 22 * U), str(v["title"]).upper()[:40], 26 * U, T["dim"], "mm", heavy=False)
        sp.append(Sprite(t.done(), bx, by + int(bh * 0.95), 0.1, "fade", 0.4))
    return sp


def vis_rule(box, v, dur, U, T):
    """Карточка правила. Одна строка текста: широкая плашка с оранжевым номером (как «01 ТИШИНА»).
    Несколько строк: бумажный лист с красной шапкой."""
    bx, by, bw, bh = box
    light_out = T.get("mode") in ("outline", "comic")
    paper = T["bg2"] if T.get("mode") == "outline" else T["paper"]
    ink = T["ink"] if not light_out or T.get("mode") == "comic" else T["line"]
    items = [str(x) for x in (v.get("items") or []) if str(x).strip()]
    if len(items) <= 1:
        big = str(v.get("value") or "").strip()[:3]
        if big.isdigit():
            big = big.zfill(2)
        title = str(v.get("title") or "ПРАВИЛО").upper()[:24]
        cw, ch = int(bw * 0.94), int(118 * U)
        pad = int(18 * U)
        p = Pen(cw + pad * 2, ch + pad * 2)
        p.rr((pad + 4 * U, pad + 7 * U, pad + cw + 4 * U, pad + ch + 7 * U), 10 * U, fill=(0, 0, 0, 90))
        p.rr((pad, pad, pad + cw, pad + ch), 10 * U, fill=paper, outline=(T["line"] if light_out else None), w=3.5 * U)
        tx0 = pad + 22 * U
        if big:
            p.rr((pad, pad, pad + ch, pad + ch), 10 * U, fill=T["red"] if T.get("mode") != "flat" else "#e8502f")
            p.tx((pad + ch / 2, pad + ch / 2), big, 56 * U, "#ffffff", "mm")
            tx0 = pad + ch + 22 * U
        tsz = min(54 * U, (cw - (tx0 - pad) - 20 * U) / max(len(title), 6) * 1.75)
        p.tx((tx0, pad + ch * (0.38 if items else 0.5)), title, tsz, ink, "lm")
        if items:
            p.tx((tx0, pad + ch * 0.76), items[0].upper()[:44], 19 * U, _mix(paper, ink, 0.55), "lm", heavy=False)
        img = p.done().rotate(-2.0, resample=Image.BICUBIC, expand=True)
        return [Sprite(img, bx + (bw - img.width) // 2, by + int(bh * 0.3), 0.2, "slide_l", 0.45)]
    cw, ch = int(bw * 0.86), int(bh * 0.78)
    pad = int(20 * U)
    p = Pen(cw + pad * 2, ch + pad * 2)
    p.rr((pad + 5 * U, pad + 8 * U, pad + cw + 5 * U, pad + ch + 8 * U), 16 * U, fill=(0, 0, 0, 80))
    p.rr((pad, pad, pad + cw, pad + ch), 16 * U, fill=paper, outline=(T["line"] if light_out else None), w=4 * U)
    p.rr((pad, pad, pad + cw, pad + 86 * U), 16 * U, fill=T["red"], outline=(T["line"] if light_out else None), w=4 * U)
    p.rr((pad + 2 * U, pad + 50 * U, pad + cw - 2 * U, pad + 86 * U), 0, fill=T["red"])
    title = str(v.get("title") or "ПРАВИЛО").upper()[:22]
    p.tx((pad + cw / 2, pad + 44 * U), title, min(44 * U, cw * 0.9 / max(len(title), 6) * 1.7), "#ffffff", "mm")
    big = str(v.get("value") or "").strip()[:4]
    y0 = pad + 112 * U
    if big:
        p.tx((pad + cw / 2, y0 + 56 * U), big, 120 * U, T["red"], "mm", stroke=3 * U, sfill=T["bg"] if not light_out else T["line"])
        y0 += 130 * U
    lines = []
    for it in items[:3]:
        lines += wrap_lines(it, 34 * U, cw * 0.86, True, 3)
    for j, l_ in enumerate(lines[:6]):
        p.tx((pad + cw / 2, y0 + 24 * U + j * 44 * U), l_, 34 * U, ink, "mm")
    img = p.done().rotate(-2.2, resample=Image.BICUBIC, expand=True)
    return [Sprite(img, bx + (bw - img.width) // 2, by + (bh - img.height) // 2, 0.2, "pop", 0.5)]


def vis_gauge(box, v, dur, U, T):
    """Круглая шкала со стрелкой (напор, заряд, температура). value 0..100 — куда встанет стрелка."""
    bx, by, bw, bh = box
    size = int(min(bw * 0.86, bh * 0.82))
    lvl = max(0.0, min(100.0, _num(v.get("value"), 20.0)))
    cx = cy = size / 2
    R = size * 0.46
    p = Pen(size, size)
    d = Dr(p, T, U)
    p.el((cx - R, cy - R, cx + R, cy + R), fill=T["bg2"] if T.get("mode") == "outline" else T["panel"],
         outline=T["line"], w=size * 0.03)
    a0, a1 = 135, 405                                   # дуга шкалы (градусы, 0 = вправо, по часовой)
    p.d.arc([(cx - R * 0.86) * SS, (cy - R * 0.86) * SS, (cx + R * 0.86) * SS, (cy + R * 0.86) * SS], a0, a0 + 54,
            fill=T["red"], width=int(size * 0.035 * SS))
    for k in range(7):
        a = math.radians(a0 + (a1 - a0) * k / 6)
        p.ln([(cx + math.cos(a) * R * 0.78, cy + math.sin(a) * R * 0.78), (cx + math.cos(a) * R * 0.9, cy + math.sin(a) * R * 0.9)],
             T["line"], size * 0.012)
        p.tx((cx + math.cos(a) * R * 0.6, cy + math.sin(a) * R * 0.6), str(k), size * 0.07, T["line"], "mm", heavy=False)
    title = str(v.get("title") or "").upper()[:14]
    if title:
        p.tx((cx, cy + R * 0.42), title, size * 0.065, T["dim"] if T.get("mode") != "outline" else T["line"], "mm", heavy=False)
    p.el((cx - size * 0.025, cy - size * 0.025, cx + size * 0.025, cy + size * 0.025), fill=T["line"])
    sp = [Sprite(p.done(), bx + (bw - size) // 2, by + int(bh * 0.04), 0.1, "pop", 0.5)]
    cache = {}
    start, end = a0 + 8, a0 + (a1 - a0) * lvl / 100.0
    t_run = max(1.0, dur * 0.6)

    def needle(lt):
        f = _ease((lt - 0.5) / t_run)
        ang = start + (end - start) * f + (math.sin(lt * 30) * 1.2 if 0.5 < lt < 0.5 + t_run else 0)
        key = int(ang * 2)
        if key in cache:
            return cache[key]
        q = Pen(size, size)
        a = math.radians(key / 2.0)
        q.ln([(cx - math.cos(a) * R * 0.12, cy - math.sin(a) * R * 0.12), (cx + math.cos(a) * R * 0.74, cy + math.sin(a) * R * 0.74)],
             T["red"], size * 0.022)
        q.el((cx - size * 0.03, cy - size * 0.03, cx + size * 0.03, cy + size * 0.03), fill=T["red"])
        cache[key] = q.done()
        return cache[key]
    sp.append(Sprite(needle(0), bx + (bw - size) // 2, by + int(bh * 0.04), 0.1, "fade", 0.3, dyn=needle))
    items = [str(x) for x in (v.get("items") or []) if str(x).strip()]
    if items:
        tg = tag_sprite(items[0].upper()[:26], bw, bh, U * 0.7, T)
        sp.append(Sprite(tg, bx + (bw - tg.width) // 2, by + int(bh * 0.04) + size - int(18 * U), 0.5 + t_run, "pop", 0.4))
    return sp


def vis_houses(box, v, dur, U, T):
    """Ряд домов. value = сколько окон загорится, по одному, с паузой: «все соседи включают свет»."""
    bx, by, bw, bh = box
    n = 6
    lit = int(max(0, min(n, _num(v.get("value"), 3))))
    hw = int(bw / (n + 0.4))
    hh = int(hw * 1.15)
    rw, rh = bw, hh + int(30 * U)
    y_top = by + int(bh * 0.36)

    def house(i, on):
        p = Pen(hw, rh)
        d = Dr(p, T, U)
        x0, w = 6 * U, hw - 12 * U
        d.rect((x0, hh * 0.3, x0 + w, hh), _mix(T["panel"], T["line"], 0.18), 2)
        d.poly([(x0 - 4 * U, hh * 0.3), (x0 + w / 2, 0), (x0 + w + 4 * U, hh * 0.3)], _mix(T["panel"], T["line"], 0.08))
        for k in range(4):
            wx = x0 + w * (0.14 + (k % 2) * 0.46)
            wy = hh * (0.42 + (k // 2) * 0.28)
            ww, wh_ = w * 0.34, hh * 0.18
            if on:
                d.glow(wx + ww / 2, wy + wh_ / 2, ww * 1.1, "#ffd470", 50)
                d.rect((wx, wy, wx + ww, wy + wh_), "#ffd04a", 1, True)
            else:
                d.rect((wx, wy, wx + ww, wy + wh_), _mix(T["bg"], "#000000", 0.35), 1)
        return p.done()
    sp = []
    for i in range(n):
        sp.append(Sprite(house(i, False), bx + int(bw * 0.02) + i * hw, y_top, 0.1 + i * 0.05, "rise", 0.4))
    times = _reveal(max(lit, 1), dur * 0.9, 0.7)
    for k in range(lit):
        idx = [0, 3, 1, 4, 2, 5][k % 6]
        sp.append(Sprite(house(idx, True), bx + int(bw * 0.02) + idx * hw, y_top, times[k], "fade", 0.25))
    p = Pen(bw, int(14 * U))
    d = Dr(p, T, U)
    d.rect((0, 2 * U, bw, 12 * U), _mix(T["bg"], "#000000", 0.4))
    sp.append(Sprite(p.done(), bx, y_top + hh, 0.1, "fade", 0.3))
    if v.get("title"):
        tg = tag_sprite(str(v["title"]).upper()[:30], bw, bh, U * 0.7, T)
        sp.append(Sprite(tg, bx + (bw - tg.width) // 2, y_top - int(70 * U), 0.5, "fall", 0.4))
    return sp


def _tick_cross_split(it):
    """Метки в списке: «+ текст» — выполнено (галочка), «- текст» — вычеркнуто (крест)."""
    s = str(it)
    if s[:2] in ("+ ", "✓ "):
        return s[2:], "ok"
    if s[:2] in ("- ", "x ", "х ", "× "):
        return s[2:], "bad"
    return s, ""


def vis_phone(box, v, dur, U, T):
    """Экран телефона: lock (часы и уведомления), call (звонок), chat (переписка), alert (экстренное оповещение)."""
    bx, by, bw, bh = box
    mode = str(v.get("value") or "lock").strip().lower()
    items = [str(x) for x in (v.get("items") or []) if str(x).strip()]
    title = str(v.get("title") or "")
    pw, ph = int(min(bw * 0.66, bh * 0.5)), int(bh * 0.96)
    p = Pen(pw + 20, ph + 20)
    p.rr((10, 10, pw + 10, ph + 10), 34 * U, fill="#0a0c12", outline="#4a5060", w=4 * U)
    p.rr((10 + 8 * U, 10 + 8 * U, pw + 10 - 8 * U, ph + 10 - 8 * U), 28 * U, fill="#0f1526")
    p.rr((10 + pw / 2 - 34 * U, 10 + 14 * U, 10 + pw / 2 + 34 * U, 10 + 26 * U), 6 * U, fill="#05070b")
    ox, oy = bx + (bw - pw) // 2 - 10, by - 10
    sp = [Sprite(p.done(), ox, oy, 0, "rise", 0.5)]
    sx, sy, sw, sh = ox + 10 + 14 * U, oy + 10 + 40 * U, pw - 28 * U, ph - 70 * U
    txt = "#e8ecf4"

    def card(text, color="#262c3d", bold=True, h=70 * U, border=None, size=None):
        c = Pen(int(sw), int(h))
        c.rr((0, 0, sw, h), 14 * U, fill=color, outline=border, w=3 * U if border else 0)
        ls = wrap_lines(text, size or 20 * U, sw * 0.88, bold, 3)
        for j, l_ in enumerate(ls):
            c.tx((sw / 2, h / 2 + (j - (len(ls) - 1) / 2) * (size or 20 * U) * 1.2), l_, size or 20 * U, txt, "mm", heavy=bold)
        return c.done()
    if mode == "call":
        name = title or "Неизвестный"
        a = Pen(int(sw), int(sw * 0.5))
        r = sw * 0.2
        a.el((sw / 2 - r, 6 * U, sw / 2 + r, 6 * U + 2 * r), fill="#c0398a")
        a.tx((sw / 2, 6 * U + r), name[:1].upper(), r * 1.1, "#ffffff", "mm")
        sp.append(Sprite(a.done(), int(sx), int(sy + sh * 0.08), 0.4, "pop", 0.4))
        t = Pen(int(sw), int(90 * U))
        t.tx((sw / 2, 24 * U), name[:14].upper(), 40 * U, txt, "mm")
        t.tx((sw / 2, 66 * U), (items[0] if items else "входящий звонок")[:26], 18 * U, "#9aa4bc", "mm", heavy=False)
        sp.append(Sprite(t.done(), int(sx), int(sy + sh * 0.08 + sw * 0.5), 0.6, "fade", 0.4))
        b = Pen(int(sw), int(80 * U))
        b.el((sw * 0.2, 0, sw * 0.2 + 64 * U, 64 * U), fill="#e5483b")
        b.el((sw * 0.8 - 64 * U, 0, sw * 0.8, 64 * U), fill="#2fa65a")
        sp.append(Sprite(b.done(), int(sx), int(sy + sh * 0.84), 0.9, "pop", 0.4, pulse=True))
    elif mode == "chat":
        t = Pen(int(sw), int(40 * U))
        t.tx((sw / 2, 20 * U), title[:26], 24 * U, "#cfd6e6", "mm")
        sp.append(Sprite(t.done(), int(sx), int(sy - 4 * U), 0.3, "fade", 0.3))
        times = _reveal(len(items), dur, 0.6)
        y = sy + 50 * U
        for i, it in enumerate(items[:6]):
            out = it.startswith(">")
            s_ = it.lstrip("> ").strip()
            ls = wrap_lines(s_, 19 * U, sw * 0.7, False, 4)
            h = (len(ls) * 24 + 22) * U
            w = min(sw * 0.82, max(text_w(l_, 19 * U, False) for l_ in ls) + 30 * U)
            c = Pen(int(sw), int(h))
            x0 = sw - w if out else 0
            c.rr((x0, 0, x0 + w, h), 16 * U, fill="#2f6fd6" if out else "#2a3148")
            for j, l_ in enumerate(ls):
                c.tx((x0 + 15 * U, 11 * U + j * 24 * U + 12 * U), l_, 19 * U, "#ffffff", "lm", heavy=False)
            sp.append(Sprite(c.done(), int(sx), int(y), times[i], "pop", 0.35))
            y += h + 10 * U
    elif mode == "alert":
        hd = card((title or "ЭКСТРЕННОЕ ОПОВЕЩЕНИЕ").upper(), "#9b1c1c", True, 64 * U, None, 19 * U)
        sp.append(Sprite(hd, int(sx), int(sy + sh * 0.12), 0.5, "pop", 0.4, pulse=True))
        y = sy + sh * 0.12 + 76 * U
        for i, it in enumerate(items[:3]):
            c = card(it, "#1f2538", False, 96 * U, "#9b1c1c", 18 * U)
            sp.append(Sprite(c, int(sx), int(y), 0.9 + i * 0.4, "rise", 0.4))
            y += 106 * U
    else:
        tm = Pen(int(sw), int(100 * U))
        tm.tx((sw / 2, 50 * U), title or "06:18", 78 * U, txt, "mm", heavy=False)
        sp.append(Sprite(tm.done(), int(sx), int(sy + sh * 0.08), 0.5, "fade", 0.5))
        y = sy + sh * 0.08 + 112 * U
        if items:
            dt = Pen(int(sw), int(34 * U))
            dt.tx((sw / 2, 17 * U), items[0][:30], 20 * U, "#9aa4bc", "mm", heavy=False)
            sp.append(Sprite(dt.done(), int(sx), int(y - 12 * U), 0.6, "fade", 0.4))
        times = _reveal(max(len(items) - 1, 1), dur, 1.0)
        yy = sy + sh * 0.5
        for i, it in enumerate(items[1:4]):
            red = it.startswith("!")
            sp.append(Sprite(card(it.lstrip("!"), "#3a1c22" if red else "#262c3d", True, 76 * U, "#e5483b" if red else None, 19 * U),
                             int(sx), int(yy), times[i], "rise", 0.4))
            yy += 86 * U
    return sp


def vis_poster(box, v, dur, U, T):
    """Лист «разыскивается» / досье: красная шапка, портрет героя, имя, строки и красный штамп."""
    bx, by, bw, bh = box
    cw, ch = int(bw * 0.8), int(bh * 0.92)
    pad = int(18 * U)
    p = Pen(cw + 2 * pad, ch + 2 * pad)
    paper = "#e9e4d4" if T.get("mode") != "outline" else T["bg2"]
    ink = "#1b1b20"
    p.rr((pad + 5 * U, pad + 8 * U, pad + cw + 5 * U, pad + ch + 8 * U), 8 * U, fill=(0, 0, 0, 90))
    p.rr((pad, pad, pad + cw, pad + ch), 8 * U, fill=paper, outline=T["line"] if T.get("mode") == "outline" else None, w=3 * U)
    p.rr((pad, pad, pad + cw, pad + 70 * U), 8 * U, fill="#c0262b")
    p.rr((pad, pad + 40 * U, pad + cw, pad + 70 * U), 0, fill="#c0262b")
    p.tx((pad + cw / 2, pad + 36 * U), str(v.get("title") or "РАЗЫСКИВАЕТСЯ").upper()[:20],
         min(40 * U, cw * 0.9 / 12 * 1.75), "#ffffff", "mm")
    name = str(v.get("value") or "").strip()
    role = role_of(name)
    fw = int(cw * 0.46)
    fx0, fy0 = pad + 24 * U, pad + 92 * U
    p.rr((fx0 - 4 * U, fy0 - 4 * U, fx0 + fw + 4 * U, fy0 + fw * 1.1 + 4 * U), 6 * U, fill="#8a8a90")
    p.rr((fx0, fy0, fx0 + fw, fy0 + fw * 1.1), 4 * U, fill="#c9ccd6")
    face = closeup_img(int(fw), role, T, "idle", 0.3)
    face = ImageOps.grayscale(face.convert("RGB")).convert("RGBA") if True else face
    face.putalpha(closeup_img(int(fw), role, T, "idle", 0.3).getchannel("A"))
    base = p.done()
    base.alpha_composite(face, (int(fx0), int(fy0)))
    q = Pen(cw + 2 * pad, ch + 2 * pad)
    tx0 = fx0 + fw + 18 * U
    nm = name.upper() or "НЕИЗВЕСТНЫЙ"
    for j, l_ in enumerate(wrap_lines(nm, 30 * U, cw - (tx0 - pad) - 16 * U, True, 3)):
        q.tx((tx0, fy0 + 20 * U + j * 36 * U), l_, 30 * U, ink, "lm")
    items = [str(x) for x in (v.get("items") or []) if str(x).strip()]
    stamp = ""
    if items and items[-1].startswith("!"):
        stamp = items[-1].lstrip("! ")
        items = items[:-1]
    y = fy0 + fw * 1.1 + 28 * U
    for it in items[:4]:
        for l_ in wrap_lines(it.upper(), 19 * U, cw - 50 * U, False, 2):
            q.tx((pad + 24 * U, y), l_, 19 * U, "#4a4a52", "lm", heavy=False)
            y += 28 * U
    base.alpha_composite(q.done())
    if stamp:
        s = Pen(cw + 2 * pad, 90 * int(U + 1))
        sw_ = min(cw * 0.9, text_w(stamp.upper(), 34 * U) + 40 * U)
        s.rr((pad + (cw - sw_) / 2, 8 * U, pad + (cw + sw_) / 2, 66 * U), 6 * U, outline="#c0262b", w=5 * U)
        s.tx((pad + cw / 2, 37 * U), stamp.upper()[:22], 34 * U, "#c0262b", "mm")
        st_img = s.done().rotate(5, resample=Image.BICUBIC, expand=True)
        base.alpha_composite(st_img, (0, int(ch - 90 * U)))
    img = base.rotate(-1.4, resample=Image.BICUBIC, expand=True)
    return [Sprite(img, bx + (bw - img.width) // 2, by - 4, 0.15, "rise", 0.5)]


def vis_choice(box, v, dur, U, T):
    """Выбор героя: карточки с портретами, имя и черта. value = номер выбранного (подсветка золотом)."""
    bx, by, bw, bh = box
    items = [str(x) for x in (v.get("items") or []) if str(x).strip()][:3]
    n = max(len(items), 1)
    pick = int(_num(v.get("value"), 0) or 0)
    t = Pen(bw, int(70 * U))
    t.tx((bw / 2, 22 * U), "ВЫБОР ЗА ВАМИ", 18 * U, T["blue"], "mm", heavy=False)
    t.tx((bw / 2, 52 * U), str(v.get("title") or "КТО ПОЙДЁТ?").upper()[:30], 32 * U, T["line"], "mm")
    sp = [Sprite(t.done(), bx, by, 0.1, "fall", 0.4)]
    gap = 14 * U
    cw = int((bw - gap * (n - 1)) / n)
    ch = int(min(bh * 0.7, cw * 1.55))
    times = _reveal(n, dur, 0.5)
    for i, it in enumerate(items):
        nm, _, tr = it.partition("|")
        p = Pen(cw, ch)
        chosen = pick == i + 1
        p.rr((0, 0, cw, ch), 16 * U, fill=T["panel"], outline=T["gold"] if chosen else _mix(T["panel"], T["line"], 0.4), w=(4 if chosen else 2) * U)
        r = cw * 0.34
        p.el((cw / 2 - r, 28 * U, cw / 2 + r, 28 * U + 2 * r), fill=_mix(T["bg"], T["line"], 0.2), outline=T["line"], w=3 * U)
        p.tx((cw / 2, 28 * U + 2 * r + 30 * U), nm.strip().upper()[:12], min(24 * U, cw * 0.9 / max(len(nm), 6) * 1.8), T["line"], "mm")
        for j, l_ in enumerate(wrap_lines(tr.strip(), 15 * U, cw * 0.88, False, 2)):
            p.tx((cw / 2, 28 * U + 2 * r + 58 * U + j * 18 * U), l_, 15 * U, T["dim"], "mm", heavy=False)
        card = p.done()
        face = closeup_img(int(r * 2.5), role_of(nm), T, "idle", 0.3)
        mask = Image.new("L", card.size, 0)
        md = ImageDraw.Draw(mask)
        md.ellipse((cw / 2 - r + 3, 28 * U + 3, cw / 2 + r - 3, 28 * U + 2 * r - 3), fill=255)
        fc = Image.new("RGBA", card.size, (0, 0, 0, 0))
        fc.paste(face, (int(cw / 2 - face.width / 2), int(28 * U + 2 * r - face.height * 0.62)), face)
        fc.putalpha(ImageChops.multiply(fc.getchannel("A"), mask))
        card.alpha_composite(fc)
        badge = Pen(cw, ch)
        br = 16 * U
        badge.el((10 * U, 10 * U, 10 * U + 2 * br, 10 * U + 2 * br), fill=T["gold"] if chosen else T["line"])
        badge.tx((10 * U + br, 10 * U + br), str(i + 1), 20 * U, "#111111", "mm")
        card.alpha_composite(badge.done())
        sp.append(Sprite(card, int(bx + i * (cw + gap)), int(by + 80 * U), times[i], "pop", 0.45))
    return sp


def vis_map(box, v, dur, U, T):
    """Карта сверху: точки «Название@x,y», вода «water@x,y,w,h», маршрут «path:x,y;x,y;...» рисуется по ходу."""
    bx, by, bw, bh = box
    size = int(min(bw, bh * 0.95))
    p = Pen(size, size)
    p.rr((0, 0, size, size), 16 * U, fill=_mix("#1f3a2a", T["bg"], 0.3) if T.get("mode") == "flat" else T["bg2"],
         outline=T["line"] if T.get("mode") != "flat" else None, w=3 * U)
    for k in range(1, 8):
        p.ln([(size * k / 8, 0), (size * k / 8, size)], _hex(T["line"], 28), 1.2 * U)
        p.ln([(0, size * k / 8), (size, size * k / 8)], _hex(T["line"], 28), 1.2 * U)
    pts, path = [], []
    for it in v.get("items") or []:
        s = str(it)
        if s.startswith("path:"):
            path = [(float(a) * size / 100, float(b) * size / 100) for a, b in
                    (q.split(",")[:2] for q in s[5:].split(";") if "," in q)]
        elif s.lower().startswith("water@"):
            nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", s[6:])]
            if len(nums) >= 4:
                p.el(((nums[0] - nums[2] / 2) * size / 100, (nums[1] - nums[3] / 2) * size / 100,
                      (nums[0] + nums[2] / 2) * size / 100, (nums[1] + nums[3] / 2) * size / 100), fill="#2a5a8a")
        elif "@" in s:
            lab, _, co = s.partition("@")
            nums = re.findall(r"-?\d+(?:\.\d+)?", co)
            if len(nums) >= 2:
                pts.append((lab.strip(), float(nums[0]) * size / 100, float(nums[1]) * size / 100))
    sp = [Sprite(p.done(), bx + (bw - size) // 2, by, 0.1, "fade", 0.5)]
    ox, oy = bx + (bw - size) // 2, by
    times = _reveal(max(len(pts), 1), dur * 0.7, 0.5)
    for i, (lab, x, y) in enumerate(pts):
        red = lab.startswith("!")
        lab = lab.lstrip("!")
        q = Pen(int(size * 0.5), int(60 * U))
        q.el((8 * U, 8 * U, 28 * U, 28 * U), fill=T["red"] if red else T["gold"], outline="#05070c", w=2 * U)
        q.rr((34 * U, 6 * U, 34 * U + text_w(lab.upper(), 17 * U) + 16 * U, 32 * U), 8 * U, fill=(0, 0, 0, 170))
        q.tx((42 * U, 19 * U), lab.upper()[:16], 17 * U, "#ffffff", "lm")
        sp.append(Sprite(q.done(), int(ox + x - 18 * U), int(oy + y - 18 * U), times[i], "pop", 0.35))
    if len(path) >= 2:
        segl = [math.dist(path[i], path[i + 1]) for i in range(len(path) - 1)]
        tot = sum(segl) or 1
        cache = {}
        t_run = max(1.0, dur * 0.6)

        def draw(lt):
            f = _ease((lt - 0.4) / t_run)
            key = int(f * 40)
            if key in cache:
                return cache[key]
            q = Pen(size, size)
            want, pts_ = tot * key / 40.0, [path[0]]
            for i, sl in enumerate(segl):
                if want <= 0:
                    break
                k = min(1.0, want / sl) if sl else 1
                pts_.append((path[i][0] + (path[i + 1][0] - path[i][0]) * k, path[i][1] + (path[i + 1][1] - path[i][1]) * k))
                want -= sl
            if len(pts_) >= 2:
                q.ln(pts_, T["gold"], 5 * U)
            cache[key] = q.done()
            return cache[key]
        sp.append(Sprite(draw(0), ox, oy, 0.3, "fade", 0.2, dyn=draw))
    if v.get("title"):
        tg = tag_sprite(str(v["title"]).upper()[:30], bw, bh, U * 0.75, T)
        sp.append(Sprite(tg, bx + (bw - tg.width) // 2, by + 6, 0.5, "fall", 0.4))
    return sp


def vis_bar(box, v, dur, U, T):
    """Полоса значения (сила, вода, заряд). value 0..100, title — подпись, items[0] — маленькая подпись."""
    bx, by, bw, bh = box
    lvl = max(0.0, min(100.0, _num(v.get("value"), 50.0)))
    w, h = int(bw * 0.88), int(70 * U)
    col = T["red"] if lvl < 30 else T["gold"] if lvl < 60 else T["green"]
    cache = {}

    def draw(lt):
        f = _ease((lt - 0.4) / max(1.0, dur * 0.5))
        key = int(f * 50)
        if key in cache:
            return cache[key]
        p = Pen(w, h + int(60 * U))
        p.tx((0, 20 * U), str(v.get("title") or "").upper()[:28], 24 * U, T["line"], "lm", heavy=False)
        p.rr((0, 40 * U, w, 40 * U + h * 0.55), 14 * U, fill=_mix(T["bg"], T["line"], 0.15))
        cur = lvl * key / 50.0
        if cur > 1:
            p.rr((0, 40 * U, max(w * cur / 100, 22 * U), 40 * U + h * 0.55), 14 * U, fill=col)
        p.tx((w, 20 * U), "%d%%" % round(cur), 34 * U, col, "rm", stroke=2 * U, sfill="#05070c")
        cache[key] = p.done()
        return cache[key]
    sp = [Sprite(draw(0), bx + (bw - w) // 2, by + int(bh * 0.35), 0.2, "fade", 0.3, dyn=draw)]
    items = [str(x) for x in (v.get("items") or []) if str(x).strip()]
    if items:
        tg = tag_sprite(items[0].upper()[:26], bw, bh, U * 0.7, T)
        sp.append(Sprite(tg, bx + (bw - tg.width) // 2, by + int(bh * 0.35) + int(110 * U), 1.0, "pop", 0.4))
    return sp


def vis_closeup(box, v, dur, U, T):
    """Крупный план лица героя (испуг, разговор). items[0] — кто, pose — выражение."""
    bx, by, bw, bh = box
    items = [str(x) for x in (v.get("items") or []) if str(x).strip()]
    role = role_of(items[0] if items else "hero")
    pose = v.get("pose") if v.get("pose") in ("scared", "talk", "idle") else infer_pose(v.get("_narr"))
    pose = pose if pose in ("scared", "talk") else "idle"
    w = int(min(bw * 0.96, bh * 0.8))
    probe = closeup_img(w, role, T, pose, 0.0)
    sp = Sprite(probe, bx + (bw - w) // 2, by + int(bh * 0.04), 0.1, "pop", 0.45,
                dyn=lambda lt: closeup_img(w, role, T, pose, lt))
    out = [sp]
    if v.get("title"):
        tg = tag_sprite(str(v["title"]).upper()[:30], bw, bh, U * 0.75, T)
        out.append(Sprite(tg, bx + (bw - tg.width) // 2, by + 4, 0.6, "fall", 0.4))
    return out


def vis_facade(box, v, dur, U, T):
    """Фасад дома с окнами. value = сколько окон горит; «mark» в items = красная рамка на тёмном окне."""
    bx, by, bw, bh = box
    cols, rows = 5, 8
    fw, fh = int(bw * 0.88), int(bh * 0.94)
    p = Pen(fw, fh)
    d = Dr(p, T, U)
    d.rect((0, 0, fw, fh), _mix(T["bg2"], T["panel"], 0.5), 6)
    cw_, ch_ = fw / cols, fh / rows
    lit_n = int(max(0, min(cols * rows, _num(v.get("value"), 8))))
    rnd = random.Random(7)
    cells = [(r_, c_) for r_ in range(rows) for c_ in range(cols)]
    rnd.shuffle(cells)
    lit = cells[:lit_n]
    dark = [c for c in cells if c not in lit]
    for r_ in range(rows):
        for c_ in range(cols):
            d.rect((c_ * cw_ + cw_ * 0.2, r_ * ch_ + ch_ * 0.18, c_ * cw_ + cw_ * 0.8, r_ * ch_ + ch_ * 0.78),
                   _mix(T["bg"], "#000000", 0.35), 2)
    sp = [Sprite(p.done(), bx + (bw - fw) // 2, by, 0.1, "fade", 0.5)]
    times = _reveal(max(len(lit), 1), dur * 0.8, 0.5)
    for i, (r_, c_) in enumerate(lit):
        q = Pen(int(cw_), int(ch_))
        dq = Dr(q, T, U)
        dq.rect((cw_ * 0.2, ch_ * 0.18, cw_ * 0.8, ch_ * 0.78), "#ffd470", 2, True)
        sp.append(Sprite(q.done(), int(bx + (bw - fw) // 2 + c_ * cw_), int(by + r_ * ch_), times[i], "fade", 0.25))
    if "mark" in [str(x).lower() for x in (v.get("items") or [])] and dark:
        r_, c_ = dark[0]
        q = Pen(int(cw_), int(ch_))
        q.rr((cw_ * 0.1, ch_ * 0.08, cw_ * 0.9, ch_ * 0.88), 3 * U, outline=T["red"], w=4 * U)
        sp.append(Sprite(q.done(), int(bx + (bw - fw) // 2 + c_ * cw_), int(by + r_ * ch_), 0.5 + dur * 0.5, "pop", 0.35, pulse=True))
    if v.get("title"):
        tg = tag_sprite(str(v["title"]).upper()[:30], bw, bh, U * 0.75, T)
        sp.append(Sprite(tg, bx + (bw - tg.width) // 2, by + 4, 0.6, "fall", 0.4))
    return sp


def chips_sprite(chips, U, T):
    """Ряд плашек статуса: «ВОДА · 0», «ЖИВЫХ · 18». Слово с «!» в начале — красная плашка."""
    size = 19 * U
    items = [str(c).strip() for c in chips if str(c).strip()][:4]
    ws = [text_w(c.lstrip("!").upper(), size, False) + 26 * U for c in items]
    h = int(34 * U)
    p = Pen(int(sum(ws) + 8 * U * len(ws) + 4), h + 4)
    x = 2
    for c, w in zip(items, ws):
        red = c.startswith("!")
        p.rr((x, 2, x + w, 2 + h), 9 * U, fill=(60, 12, 14, 200) if red else (0, 0, 0, 160),
             outline=T["red"] if red else _hex(T["line"], 90), w=2 * U)
        p.tx((x + w / 2, 2 + h / 2), c.lstrip("!").upper(), size, T["red"] if red else "#e8ecf4", "mm", heavy=False)
        x += w + 8 * U
    return p.done()


def progress_sprite(spec, U, T):
    """Точки прогресса «2/4» над заголовком: пройденные красные, остальные тёмные."""
    m = re.match(r"^\s*(\d+)\s*/\s*(\d+)", str(spec))
    if not m:
        return None
    k, n = int(m.group(1)), max(1, min(8, int(m.group(2))))
    r = 12 * U
    p = Pen(int(n * (r * 2 + 8 * U) + 6), int(r * 2 + 6))
    for i in range(n):
        x = 3 + i * (r * 2 + 8 * U)
        done = i < k
        p.el((x, 3, x + 2 * r, 3 + 2 * r), fill=T["red"] if done else (0, 0, 0, 120),
             outline=None if done else _hex(T["line"], 110), w=2 * U)
        p.tx((x + r, 3 + r), str(i + 1), 15 * U, "#ffffff" if done else _hex(T["line"], 160) and T["dim"], "mm")
    return p.done()


def stamp_sprite(text, U, T):
    """Красный штамп-надпись под углом: «НЕ ВЫХОДИТЬ К ТРАССЕ»."""
    size = 46 * U
    lines = wrap_lines(str(text).upper(), size, 600 * U, True, 2)
    w = int(max(text_w(l_, size) for l_ in lines) + 50 * U)
    h = int(len(lines) * size * 1.15 + 34 * U)
    pad = int(14 * U)
    p = Pen(w + pad * 2, h + pad * 2)
    p.rr((pad, pad, pad + w, pad + h), 8 * U, outline="#d93a2e", w=5 * U, fill=(20, 4, 4, 150))
    for j, l_ in enumerate(lines):
        p.tx((pad + w / 2, pad + 17 * U + size * 0.58 + j * size * 1.15), l_, size, "#e8453a", "mm")
    return p.done().rotate(6, resample=Image.BICUBIC, expand=True)


def bubble_sprite(text, U, T):
    """Реплика героя в облачке с хвостиком."""
    size = 26 * U
    lines = wrap_lines(str(text), size, 380 * U, True, 3)
    w = int(max(text_w(l_, size) for l_ in lines) + 40 * U)
    h = int(len(lines) * size * 1.25 + 28 * U)
    p = Pen(w + 20, h + int(30 * U))
    p.rr((10, 10, 10 + w, 10 + h), 18 * U, fill="#f4f4f6", outline="#111111", w=3 * U)
    p.pg([(10 + w * 0.3, 10 + h - 2), (10 + w * 0.3 + 26 * U, 10 + h - 2), (10 + w * 0.3 + 6 * U, 10 + h + 24 * U)], "#f4f4f6")
    p.ln([(10 + w * 0.3, 10 + h), (10 + w * 0.3 + 6 * U, 10 + h + 24 * U), (10 + w * 0.3 + 26 * U, 10 + h)], "#111111", 3 * U)
    for j, l_ in enumerate(lines):
        p.tx((10 + w / 2, 10 + 14 * U + size * 0.62 + j * size * 1.25), l_, size, "#15151a", "mm")
    return p.done()


def hud_sprite(text, U, T, x, y):
    """Плашка с таймером или днём в углу кадра. Красная точка мигает."""
    text = str(text)[:18]
    size = 30 * U
    tw_ = text_w(text, size)
    w, h = int(tw_ + 84 * U), int(54 * U)
    base = Pen(w, h)
    mode = T.get("mode")
    base.rr((0, 0, w, h), 14 * U, fill=(T["bg2"] if mode == "outline" else (0, 0, 0, 170)),
            outline=(T["line"] if mode in ("outline", "comic") else _mix("#000000", "#ffffff", 0.25)), w=3 * U)
    base.tx((h + 8 * U + (w - h - 8 * U - 12 * U) / 2, h / 2), text, size, T["line"] if mode == "outline" else "#ffffff", "mm")
    on, off = Pen(w, h), Pen(w, h)
    for q, col in ((on, T["red"]), (off, _mix(T["red"], "#000000", 0.55))):
        q.el((16 * U, h / 2 - 9 * U, 34 * U, h / 2 + 9 * U), fill=col)
    b = base.done()
    imgs = []
    for q in (on, off):
        im = b.copy()
        im.alpha_composite(q.done())
        imgs.append(im)
    sp = Sprite(imgs[0], x - w, y, 0.35, "pop", 0.4, dyn=lambda lt, imgs=imgs: imgs[0] if int(lt * 2) % 2 == 0 else imgs[1])
    return sp


VISUALS = {"building": vis_building, "plan": vis_plan, "list": vis_list, "counter": vis_counter,
           "cards": vis_cards, "scene": vis_scene, "chart": vis_chart, "dots": vis_dots,
           "text": vis_text, "outro": vis_outro, "objects": vis_objects, "custom": vis_custom, "rule": vis_rule, "gauge": vis_gauge, "houses": vis_houses,
           "phone": vis_phone, "poster": vis_poster, "choice": vis_choice, "map": vis_map, "bar": vis_bar,
           "closeup": vis_closeup, "facade": vis_facade}


# ---------------------------------------------------------------- звуки и эффекты по времени
# имя события: звук, сколько раз, пауза между, громкость, экранный эффект, длительность эффекта
INFO_EFFECTS = {
    "knock": dict(snd="knock", n=3, gap=0.34, vol=0.95, ru="стук"),
    "footsteps": dict(snd="footstep", n=4, gap=0.52, vol=0.8, ru="шаги"),
    "creak": dict(snd="creak", vol=0.8, ru="скрип"),
    "slam": dict(snd="slam", vol=1.0, vis="shake", dur=0.5, ru="хлопок, удар двери"),
    "hit": dict(snd="hit", vol=0.9, vis="zoom_hit", dur=0.4, ru="тяжёлый удар"),
    "whoosh": dict(snd="whoosh", vol=0.7, ru="свист, пролёт"),
    "heartbeat": dict(snd="heartbeat", n=3, gap=0.86, vol=0.95, ru="сердцебиение"),
    "alarm": dict(snd="alarm", vol=0.55, ru="сирена, сигнал"),
    "thunder": dict(snd="thunder", vol=0.95, vis="flash", dur=0.5, ru="гром и вспышка"),
    "drip": dict(snd="drip", n=2, gap=0.6, vol=0.7, ru="капли"),
    "static": dict(snd="static", vol=0.5, ru="помехи"),
    "click": dict(snd="click", vol=0.8, ru="щелчок"),
    "wind_gust": dict(snd="wind_gust", vol=0.7, ru="порыв ветра"),
    "lock": dict(snd="lock", vol=0.8, ru="замок"),
    "flash": dict(snd="flash_pop", vol=0.6, vis="flash", dur=0.5, ru="вспышка"),
    "blackout": dict(snd="power_down", vol=0.95, vis="blackout", dur=1.6, ru="блэкаут, свет гаснет"),
    "red_blink": dict(snd="alarm", vol=0.45, vis="red_blink", dur=1.8, ru="красное мигание"),
    "zoom_hit": dict(snd="hit", vol=0.85, vis="zoom_hit", dur=0.4, ru="ударный зум"),
    "shake": dict(snd="slam", vol=0.7, vis="shake", dur=0.7, ru="тряска кадра"),
    "flicker": dict(snd="static", vol=0.3, vis="flicker", dur=1.4, ru="мерцание света"),
    "door_knock": dict(snd="knock", n=3, gap=0.34, vol=0.95, vis="door_knock", dur=1.2, ru="стук, дверь дрожит"),
    "door_open": dict(snd="creak", vol=0.85, vis="door_open", dur=1.4, ru="дверь открывается"),
    "door_close": dict(snd="slam", vol=0.95, vis="door_close", dur=0.6, ru="дверь закрывается"),
}
INFO_AMBIENCE = {"": "Авто", "off": "Без фона", "wind": "Ветер", "rain": "Дождь", "night": "Ночь", "city": "Город",
                 "waves": "Волны", "fire": "Огонь", "clock": "Часы", "heartbeat": "Сердцебиение"}
_S = "44100"
INFO_SYNTH = {   # имя: (фильтр ffmpeg, секунды)
    "knock": ("aevalsrc='0.9*sin(2*PI*85*t)*exp(-28*t)':d=0.3:s=44100[a];anoisesrc=d=0.3:c=brown:a=0.8:r=44100,"
              "lowpass=f=450,afade=t=out:st=0:d=0.15[b];[a][b]amix=inputs=2:duration=longest,volume=2,"
              "alimiter=limit=0.95", 0.3),
    "footstep": ("aevalsrc='0.6*sin(2*PI*110*t)*exp(-30*t)':d=0.2:s=44100[a];anoisesrc=d=0.2:c=brown:a=0.9:r=44100,"
                 "lowpass=f=700,afade=t=out:st=0:d=0.17[b];[a][b]amix=inputs=2:duration=longest,volume=2.2,"
                 "alimiter=limit=0.95", 0.2),
    "creak": ("aevalsrc='0.42*sin(2*PI*(170+80*sin(2*PI*2.5*t)+60*t)*t)*(1-exp(-8*t))*exp(-0.9*t)'"
              ":d=1.8:s=44100,highpass=f=120,alimiter=limit=0.9", 1.8),
    "slam": ("aevalsrc='0.95*sin(2*PI*62*t)*exp(-8*t)':d=0.9:s=44100[a];anoisesrc=d=0.9:c=brown:a=0.9:r=44100,"
             "lowpass=f=900,afade=t=out:st=0:d=0.4[b];[a][b]amix=inputs=2:duration=longest,volume=2.2,"
             "alimiter=limit=0.95", 0.9),
    "whoosh": ("anoisesrc=d=0.9:c=pink:a=0.8:r=44100,bandpass=f=900:width_type=h:w=1800,"
               "afade=t=in:st=0:d=0.45,afade=t=out:st=0.45:d=0.45,volume=1.8", 0.9),
    "heartbeat": ("aevalsrc='0.9*sin(2*PI*55*t)*exp(-14*t)+0.7*sin(2*PI*50*(t-0.28))*exp(-16*(t-0.28))*gt(t,0.28)'"
                  ":d=0.85:s=44100,alimiter=limit=0.95", 0.85),
    "alarm": ("aevalsrc='0.32*sin(2*PI*880*t)*lt(mod(t,0.5),0.22)':d=1.0:s=44100", 1.0),
    "thunder": ("anoisesrc=d=3:c=brown:a=1:r=44100,lowpass=f=300,afade=t=in:st=0:d=0.05,"
                "afade=t=out:st=0.2:d=2.8,volume=3,alimiter=limit=0.95", 3.0),
    "drip": ("aevalsrc='0.5*sin(2*PI*(1400-900*t)*t)*exp(-22*t)':d=0.35:s=44100", 0.35),
    "static": ("anoisesrc=d=1.2:c=white:a=0.3:r=44100,bandpass=f=2500:width_type=h:w=3000,tremolo=f=14:d=0.7,"
               "afade=t=out:st=0.8:d=0.4", 1.2),
    "click": ("aevalsrc='0.8*sin(2*PI*1800*t)*exp(-260*t)':d=0.1:s=44100", 0.1),
    "wind_gust": ("anoisesrc=d=3.5:c=pink:a=0.7:r=44100,lowpass=f=650,afade=t=in:st=0:d=1.4,"
                  "afade=t=out:st=1.8:d=1.7,volume=2", 3.5),
    "lock": ("aevalsrc='0.7*sin(2*PI*900*t)*exp(-120*t)+0.7*sin(2*PI*700*(t-0.18))*exp(-120*(t-0.18))*gt(t,0.18)'"
             ":d=0.4:s=44100", 0.4),
    "flash_pop": ("aevalsrc='0.6*sin(2*PI*(900-700*t)*t)*exp(-20*t)':d=0.3:s=44100", 0.3),
    "power_down": ("aevalsrc='0.45*sin(2*PI*(60*t+185*(1-exp(-4*t))))*exp(-2*t)':d=1.4:s=44100,"
                   "alimiter=limit=0.95", 1.4),
}
SOUND_EXTS = (".wav", ".mp3", ".m4a", ".ogg", ".flac")


def user_sfx_dir():
    d = OUT_ROOT / "sfx_user"
    d.mkdir(parents=True, exist_ok=True)
    return d


def info_sound_names():
    """Имена звуков, доступные ИИ: встроенные эффекты и файлы пользователя из папки «Мои звуки»."""
    names = set(INFO_EFFECTS)
    try:
        for f in user_sfx_dir().iterdir():
            if f.suffix.lower() in SOUND_EXTS:
                names.add(f.stem.lower())
    except Exception:
        pass
    return sorted(names)


def info_sound(name):
    """Файл звука: сначала ваш из папки «Мои звуки» (качественная запись), иначе встроенный синтез."""
    name = str(name).strip().lower()
    for ext in SOUND_EXTS:
        p = user_sfx_dir() / (name + ext)
        if p.exists():
            return p
    if name == "hit":
        return hit_file()
    if name in INFO_SYNTH:
        p = OUT_ROOT / "_cache" / "sfx" / f"{name}.wav"
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            _synth(name, p)
        return p
    return None


def _synth(name, p):
    flt, d = INFO_SYNTH[name]
    parts = flt.split(",aformat")[0]
    graph = parts + ",aformat=sample_rates=44100:channel_layouts=stereo[o]"
    run(["ffmpeg", "-y", "-loglevel", "error", "-filter_complex", graph, "-map", "[o]", "-t", f"{d}", p])


def info_ambience(name):
    name = str(name or "").strip().lower()
    if not name:
        return None
    for ext in SOUND_EXTS:
        p = user_sfx_dir() / ("amb_" + name + ext)
        if p.exists():
            return p
    p = HERE / "sfx" / f"{name}.mp3"
    return p if p.exists() else None


def sanitize_fx(fx):
    out = []
    for e in (fx or [])[:10]:
        if not isinstance(e, dict):
            continue
        t = re.sub(r"[^\w]", "", str(e.get("type", "")).lower())[:24]
        if not t:
            continue
        n = {"type": t}
        if e.get("word") not in (None, ""):
            n["word"] = int(max(1, min(_fnum(e.get("word"), 1), 200)))
        elif e.get("t") not in (None, ""):
            n["t"] = max(0.0, min(_fnum(e.get("t")), 120.0))
        else:
            n["word"] = 1
        if e.get("vol") not in (None, ""):
            n["vol"] = max(0.0, min(_fnum(e.get("vol"), 1), 1.6))
        out.append(n)
    return out


def fx_to_text(fx):
    lines = []
    for e in fx or []:
        when = f"слово {e['word']}" if "word" in e else f"{e.get('t', 0):g} с"
        lines.append(f"{when}: {e['type']}")
    return "\n".join(lines)


def parse_fx_text(txt):
    out = []
    for line in str(txt).splitlines():
        m = re.match(r"^\s*(?:(?:слово|word|w)\s*(\d+)|(\d+(?:[.,]\d+)?)\s*(?:с|s|сек)?)\s*[:\-]?\s*([\w]+)", line, flags=re.I)
        if not m:
            continue
        e = {"type": m.group(3).lower()}
        if m.group(1):
            e["word"] = int(m.group(1))
        else:
            e["t"] = float(m.group(2).replace(",", "."))
        out.append(e)
    return sanitize_fx(out)


def resolve_fx(sc, dur):
    """События сцены со временем в секундах. «слово N» = момент, когда диктор произносит N-е слово."""
    words = str(sc.get("narration", "")).split()
    tot = float(sum(len(w) + 2 for w in words)) or 1.0
    span = max(0.5, dur - 0.35)
    res = []
    for e in sc.get("fx") or []:
        spec = INFO_EFFECTS.get(e.get("type"), {})
        if "t" in e:
            t = float(e["t"])
        else:
            idx = max(1, min(int(e.get("word", 1)), max(len(words), 1))) - 1
            t = 0.12 + sum(len(w) + 2 for w in words[:idx]) / tot * span
        res.append({"type": e["type"], "t": min(t, max(dur - 0.2, 0.0)), "vol": float(e.get("vol", 1.0)),
                    "dur": float(spec.get("dur", 0.6)), "vis": spec.get("vis"), "snd": spec.get("snd", e["type"]),
                    "n": int(spec.get("n", 1)), "gap": float(spec.get("gap", 0.4)),
                    "base": float(spec.get("vol", 0.8))})
    return sorted(res, key=lambda r: r["t"])


def info_all_events(sc, dur, proj):
    """Эффекты сцены + собственные звуки предметов (если включены)."""
    ev = resolve_fx(sc, dur)
    if (proj or {}).get("objsounds", True):
        ev += visual_sounds(sc, dur, (proj or {}).get("snd_lib"))
    return ev


def info_scene_tune(sc, proj):
    """Тип голоса, темп и тон сцены поверх общих настроек видео."""
    mood = sc.get("mood") or (proj or {}).get("mood_key", "")
    rate = int((proj or {}).get("tempo", 0)) + int(sc.get("rate_off", 0))
    return tune_str({"mood": mood, "rate": rate, "pitch": int(sc.get("pitch_off", 0))})


def info_scene_mix(folder, sc, mp3, dur, k, fx, sounds_on=True, amb_vol=0.17):
    """Голос + фон + звуки событий точно по времени -> один wav. Без звуков возвращает исходный mp3."""
    if not sounds_on:
        return mp3
    snd = []
    for e in fx:
        f = e.get("file") or info_sound(e["snd"])
        if not f:
            continue
        for i in range(e["n"]):
            snd.append((f, e["t"] + i * e["gap"], e["base"] * e["vol"]))
    amb = info_ambience(sc.get("ambience") or SETTING_AMBIENCE.get(
        str((sc.get("visual") or {}).get("value", "")).lower() if (sc.get("visual") or {}).get("type") == "scene" else "", ""))
    if not snd and not amb:
        return mp3
    snd = snd[:24]
    out = Path(folder) / "clips" / f"mix_{k:03d}.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    ins, flt, labels = ["-i", str(mp3)], [], []
    fmt = "aresample=44100,aformat=channel_layouts=stereo"
    flt.append(f"[0:a]{fmt},apad=pad_dur={dur:.2f},atrim=0:{dur:.3f}[v]")
    labels.append("[v]")
    idx = 1
    if amb:
        ins += ["-stream_loop", "-1", "-i", str(amb)]
        flt.append(f"[{idx}:a]{fmt},volume={amb_vol},afade=t=in:d=0.5,atrim=0:{dur:.3f},"
                   f"afade=t=out:st={max(dur - 0.6, 0):.2f}:d=0.6[amb]")
        labels.append("[amb]")
        idx += 1
    for j, (f, t, v) in enumerate(snd):
        ins += ["-i", str(f)]
        ms = int(max(t, 0) * 1000)
        flt.append(f"[{idx}:a]{fmt},volume={min(v, 1.6):.2f},adelay={ms}|{ms},apad=pad_dur={dur:.2f},"
                   f"atrim=0:{dur:.3f}[e{j}]")
        labels.append(f"[e{j}]")
        idx += 1
    flt.append("".join(labels) + f"amix=inputs={len(labels)}:duration=longest:dropout_transition=0,"
               f"volume={len(labels)},alimiter=limit=0.95,atrim=0:{dur:.3f}[o]")
    run(["ffmpeg", "-y", "-loglevel", "error", *ins, "-filter_complex", ";".join(flt), "-map", "[o]",
         "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2", out])
    return out


# ---- дверь, которая открывается и дрожит
def door_geom(bw, bh):
    ground = bh * 0.84
    return ground, bw * 0.36, ground * 0.82, bw * 0.46


def _ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def door_amount(fx, t):
    ev = [e for e in fx if e["vis"] in ("door_open", "door_close")]
    val = 0.0
    for i, e in enumerate(ev):
        tgt, d = (1.0, 0.95) if e["vis"] == "door_open" else (0.0, 0.45)
        nxt = ev[i + 1]["t"] if i + 1 < len(ev) else 1e9
        if t < e["t"]:
            break
        if t < nxt:
            return val + (tgt - val) * _ease((t - e["t"]) / d)
        val = val + (tgt - val) * _ease((nxt - e["t"]) / d)
    return val


def door_shake(fx, t, U):
    off = 0.0
    for e in fx:
        if e["vis"] != "door_knock" and e["type"] != "knock":
            continue
        for i in range(e["n"]):
            dt = t - (e["t"] + i * e["gap"])
            if 0 <= dt < 0.3:
                off += 7 * U * math.exp(-20 * dt) * math.cos(dt * 70)
    return off


def door_dyn(bw, bh, U, T, fx):
    ground, dw, dh, dx = door_geom(bw, bh)
    pad = int(16 * U)
    spill = int(dw * 0.9)
    floor_h = int(bh - ground)
    rw, rh = int(dw + 2 * pad + spill), int(dh + 2 * pad + floor_h)
    cache = {}

    def draw(lt):
        amt = door_amount(fx, lt)
        off = door_shake(fx, lt, U)
        key = (int(amt * 40), int(off))
        if key in cache:
            return cache[key]
        p = Pen(rw, rh)
        lx, ly = pad, pad
        p.rr((lx - 10 * U, ly - 10 * U, lx + dw + 10 * U, ly + dh), 3, fill="#2a1d14")
        p.rr((lx, ly, lx + dw, ly + dh), 2, fill=_mix("#0b0d14", "#f3d98a", min(1.0, amt * 0.95)))
        if amt > 0.03:
            p.pg([(lx, ly + dh), (lx + dw, ly + dh), (lx + dw + spill * amt, ly + dh + floor_h * 0.95),
                  (lx + dw * 0.1, ly + dh + floor_h * 0.95)], _hex(T["gold"], int(120 * amt)))
        w = max(2.0, dw * math.cos(amt * 1.25))
        sk = dh * 0.05 * amt
        x0 = lx + off
        p.pg([(x0, ly), (x0 + w, ly + sk), (x0 + w, ly + dh - sk), (x0, ly + dh)], "#6b4a2f")
        if amt < 0.6:
            for (a, b, c, d_) in ((0.12, 0.08, 0.88, 0.42), (0.12, 0.5, 0.88, 0.9)):
                p.rr((x0 + w * a, ly + dh * b, x0 + w * c, ly + dh * d_), 3, outline="#4a321f", w=3 * U)
            p.el((x0 + w * 0.82 - 9 * U, ly + dh * 0.54 - 9 * U, x0 + w * 0.82 + 9 * U, ly + dh * 0.54 + 9 * U), fill="#c9c2b0")
        cache[key] = p.done()
        return cache[key]
    return Sprite(None, 0, 0, 0.0, "fade", 0.5, dyn=draw), int(dx - pad), int(ground - dh - pad)


# ---------------------------------------------------------------- свой звук у каждого предмета и схемы
INFO_SYNTH.update({
    "tick": ("aevalsrc='0.7*sin(2*PI*1500*t)*exp(-200*t)+0.45*sin(2*PI*600*t)*exp(-120*t)':d=0.1:s=44100", 0.1),
    "pop": ("aevalsrc='0.55*sin(2*PI*(500+800*t)*t)*exp(-40*t)':d=0.15:s=44100", 0.15),
    "ring": ("aevalsrc='0.28*(sin(2*PI*440*t)+sin(2*PI*480*t))*lt(mod(t,0.5),0.22)*lt(t,1.0)':d=1.1:s=44100", 1.1),
    "ding": ("aevalsrc='0.5*sin(2*PI*1320*t)*exp(-5*t)+0.25*sin(2*PI*2640*t)*exp(-8*t)':d=1.1:s=44100", 1.1),
    "bell": ("aevalsrc='0.4*(sin(2*PI*520*t)+0.6*sin(2*PI*1330*t)+0.4*sin(2*PI*2100*t))*exp(-3*t)':d=1.8:s=44100", 1.8),
    "engine": ("aevalsrc='0.35*sin(2*PI*(38+10*sin(2*PI*3*t))*t)+0.2*sin(2*PI*76*t)+0.12*sin(2*PI*114*t)':d=2.2:s=44100,"
               "afade=t=in:d=0.2,afade=t=out:st=1.4:d=0.8,alimiter=limit=0.9", 2.2),
    "crackle": ("aevalsrc='0.9*(random(0)-0.5)*lt(random(1),0.035)':d=1.6:s=44100,highpass=f=500,"
                "afade=t=out:st=1.0:d=0.6,volume=2", 1.6),
    "keys": ("aevalsrc='0.3*(sin(2*PI*3200*t)+0.7*sin(2*PI*4100*t))*exp(-30*mod(t,0.11))*lt(t,0.5)':d=0.55:s=44100", 0.55),
    "pen": ("anoisesrc=d=0.35:c=white:a=0.3:r=44100,bandpass=f=3500:width_type=h:w=3000,tremolo=f=25:d=0.8,"
            "afade=t=out:st=0.18:d=0.17,volume=1.5", 0.35),
    "strike": ("anoisesrc=d=0.5:c=white:a=0.6:r=44100,highpass=f=2000,afade=t=in:d=0.05,afade=t=out:st=0.15:d=0.35", 0.5),
    "pour": ("anoisesrc=d=1.3:c=pink:a=0.5:r=44100,bandpass=f=2500:width_type=h:w=2500,afade=t=in:d=0.2,"
             "afade=t=out:st=0.8:d=0.5,volume=1.6", 1.3),
    "beep": ("aevalsrc='0.33*sin(2*PI*1000*t)*lt(mod(t,0.25),0.12)':d=0.75:s=44100", 0.75),
    "thud": ("aevalsrc='0.9*sin(2*PI*70*t)*exp(-14*t)':d=0.5:s=44100", 0.5),
})
# предмет -> (звук, раз, пауза, громкость)
OBJECT_SOUNDS = {
    "clock": ("tick", 5, 0.5, 0.55), "phone": ("ring", 1, 0, 0.55), "lift": ("ding", 1, 0, 0.6),
    "car": ("engine", 1, 0, 0.5), "fire": ("crackle", 1, 0, 0.6), "heart": ("heartbeat", 3, 0.86, 0.8),
    "key": ("keys", 1, 0, 0.6), "lock": ("lock", 1, 0, 0.7), "drop": ("drip", 2, 0.5, 0.7),
    "door": ("knock", 3, 0.34, 0.8), "tool": ("hit", 1, 0, 0.6), "bell": ("bell", 1, 0, 0.6),
    "radio": ("static", 1, 0, 0.5), "snow": ("wind_gust", 1, 0, 0.5), "matches": ("strike", 1, 0, 0.6),
    "water": ("pour", 1, 0, 0.5), "knife": ("whoosh", 1, 0, 0.6), "box": ("thud", 1, 0, 0.8),
    "lamp": ("click", 1, 0, 0.7), "flashlight": ("click", 1, 0, 0.7), "battery": ("beep", 1, 0, 0.5),
    "thermo": ("tick", 2, 0.3, 0.4), "stairs": ("footstep", 4, 0.45, 0.7), "skull": ("heartbeat", 2, 0.86, 0.6),
    "tent": ("wind_gust", 1, 0, 0.45), "candle": ("strike", 1, 0, 0.5), "bed": ("thud", 1, 0, 0.5),
    "food": ("click", 1, 0, 0.6), "backpack": ("thud", 1, 0, 0.5), "map": ("pen", 1, 0, 0.6),
    "rope": ("whoosh", 1, 0, 0.5), "blanket": ("whoosh", 1, 0, 0.4), "medkit": ("click", 2, 0.15, 0.7),
    "tree": ("wind_gust", 1, 0, 0.4), "house": ("creak", 1, 0, 0.5), "sun": ("ding", 1, 0, 0.35),
    "moon": ("wind_gust", 1, 0, 0.3), "person": ("footstep", 3, 0.5, 0.6), "arrow": ("whoosh", 1, 0, 0.6),
}
SETTING_AMBIENCE = {"city": "city", "window": "wind", "road": "wind", "room": "clock"}


def find_object_name(word, icons=None):
    w = str(word).strip().lower()
    best, score = None, 0
    for n, (kws, _shp) in OBJECTS.items():
        for kw in kws:
            if kw in w and len(kw) > score:
                best, score = n, len(kw)
    return best


def sanitize_spec(sp):
    """Рецепт звука от ИИ: безопасные числа вместо произвольных команд ffmpeg."""
    if not isinstance(sp, dict):
        return None
    kind = str(sp.get("kind", "")).lower()
    if kind not in ("tone", "sweep", "click", "noise", "pulse"):
        return None

    def num(k, d, lo, hi):
        return max(lo, min(_fnum(sp.get(k), d), hi))
    out = {"kind": kind, "f": num("f", 440, 30, 9000), "f2": num("f2", 200, 30, 9000),
           "dur": num("dur", 0.4, 0.05, 3.0), "decay": num("decay", 6, 0, 300),
           "lp": num("lp", 0, 0, 16000), "hp": num("hp", 0, 0, 16000), "period": num("period", 0.2, 0.04, 1.0),
           "n": int(num("n", 1, 1, 12)), "gap": num("gap", 0.3, 0.05, 2.0), "vol": num("vol", 0.6, 0.1, 1.0),
           "noise": str(sp.get("noise", "white")).lower() if str(sp.get("noise", "")).lower() in ("white", "pink", "brown") else "white"}
    return out


def synth_spec_file(spec):
    spec = sanitize_spec(spec)
    if not spec:
        return None
    key = hashlib.md5(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]
    p = OUT_ROOT / "_cache" / "sfx_ai" / f"{key}.wav"
    if p.exists():
        return p
    p.parent.mkdir(parents=True, exist_ok=True)
    d, f, f2, dec = spec["dur"], spec["f"], spec["f2"], spec["decay"]
    k = spec["kind"]
    if k == "tone":
        g = f"aevalsrc='0.6*sin(2*PI*{f:g}*t)*exp(-{dec:g}*t)':d={d:g}:s=44100"
    elif k == "click":
        g = f"aevalsrc='0.8*sin(2*PI*{f:g}*t)*exp(-{max(dec, 60):g}*t)':d={min(d, 0.4):g}:s=44100"
    elif k == "sweep":
        g = (f"aevalsrc='0.6*sin(2*PI*({f:g}*t+({f2:g}-{f:g})*t*t/(2*{d:g})))*exp(-{dec:g}*t)':d={d:g}:s=44100")
    elif k == "pulse":
        g = f"aevalsrc='0.5*sin(2*PI*{f:g}*t)*lt(mod(t,{spec['period']:g}),{spec['period'] / 2:g})':d={d:g}:s=44100"
    else:
        g = f"anoisesrc=d={d:g}:c={spec['noise']}:a=0.7:r=44100"
        if spec["hp"]:
            g += f",highpass=f={spec['hp']:g}"
        if spec["lp"]:
            g += f",lowpass=f={spec['lp']:g}"
        g += f",afade=t=in:d={min(0.05, d / 3):g},afade=t=out:st={d * 0.4:g}:d={d * 0.6:g}"
    run(["ffmpeg", "-y", "-loglevel", "error", "-filter_complex",
         g + ",aformat=sample_rates=44100:channel_layouts=stereo,alimiter=limit=0.95[o]", "-map", "[o]", p])
    return p


def _obj_event(name, t, snd_lib=None, word=""):
    """Событие звука для предмета: свой рецепт ИИ, иначе встроенный по имени предмета."""
    lib = snd_lib or {}
    w = str(word).strip().lower()
    spec = lib.get(w)
    if spec:
        sp = sanitize_spec(spec)
        if sp:
            f = synth_spec_file(sp)
            return {"type": "auto", "t": t, "vol": 1.0, "dur": 0, "vis": None, "snd": "", "file": f,
                    "n": sp["n"], "gap": sp["gap"], "base": sp["vol"]}
    if name in OBJECT_SOUNDS:
        s, n, gap, vol = OBJECT_SOUNDS[name]
        return {"type": "auto", "t": t, "vol": 1.0, "dur": 0, "vis": None, "snd": s, "n": n, "gap": gap,
                "base": vol}
    return None


def visual_sounds(sc, dur, snd_lib=None):
    """Звуки, которые «играет» сам рисунок: тикает таймер, звонит телефон, дзынь у лифта, шаги по ступеням…"""
    v = sc.get("visual") or {}
    typ = v.get("type")
    ev = []

    def add(e):
        if e:
            ev.append(e)
    items = [str(x) for x in v.get("items", [])]
    if typ == "objects":
        words = split_words(items)[:9]
        times = _reveal(len(words), dur)
        for w, t in zip(words, times):
            add(_obj_event(find_object_name(w), t + 0.12, snd_lib, w))
    elif typ == "plan":
        rooms = items[:4]
        times = _reveal(max(len(rooms), 2), dur)
        for k, it in enumerate(rooms):
            _n, _, rest = it.partition(":")
            things = [x.strip() for x in re.split(r"[,;]", rest) if x.strip()][:4]
            for j, th in enumerate(things):
                add(_obj_event(find_object_name(th), times[k] + 0.3 + j * 0.2, snd_lib, th))
    elif typ == "counter":
        raw = str(v.get("value", ""))
        n0 = _num(raw)
        if ":" in raw:
            n_ticks = int(max(2, min(dur - 0.4, 14)))
            add({"type": "auto", "t": 0.2, "vol": 1.0, "dur": 0, "vis": None, "snd": "tick", "n": n_ticks,
                 "gap": 1.0, "base": 0.55})
        elif n0 and n0 > 1:
            n_ticks = int(min(n0, 24))
            span = max(0.8, dur * 0.65)
            add({"type": "auto", "t": 0.2, "vol": 1.0, "dur": 0, "vis": None, "snd": "tick", "n": n_ticks,
                 "gap": span / n_ticks, "base": 0.4})
    elif typ == "dots":
        n = int(min(max(_num(v.get("value"), 10), 2), 40))
        span = max(1.0, dur * 0.72)
        add({"type": "auto", "t": 0.2, "vol": 1.0, "dur": 0, "vis": None, "snd": "tick", "n": min(n, 24),
             "gap": span / n, "base": 0.5})
    elif typ == "list":
        times = _reveal(len(items[:12]), dur)
        for t in times:
            add({"type": "auto", "t": t, "vol": 1.0, "dur": 0, "vis": None, "snd": "pen", "n": 1, "gap": 0,
                 "base": 0.5})
    elif typ == "cards":
        for t in _reveal(len(items[:3]), dur):
            add({"type": "auto", "t": t, "vol": 1.0, "dur": 0, "vis": None, "snd": "pop", "n": 1, "gap": 0,
                 "base": 0.6})
    elif typ == "chart":
        add({"type": "auto", "t": 0.25, "vol": 1.0, "dur": 0, "vis": None, "snd": "whoosh", "n": 1, "gap": 0,
             "base": 0.5})
    elif typ == "building":
        marks = [x for x in items if _num(x) is not None][:6]
        for k, t in enumerate(_reveal(len(marks), dur)):
            add({"type": "auto", "t": t, "vol": 1.0, "dur": 0, "vis": None, "snd": "click" if k == 0 else "alarm",
                 "n": 1, "gap": 0, "base": 0.45})
    elif typ == "scene":
        if str(v.get("value", "")).lower().startswith("stairs"):
            add({"type": "auto", "t": 0.5, "vol": 1.0, "dur": 0, "vis": None, "snd": "footstep", "n": 4,
                 "gap": 0.5, "base": 0.6})
    return ev[:20]


# ---------------------------------------------------------------- сцена и композитор
def _alpha_img(img, a):
    if a >= 0.999:
        return img
    img = img.copy()
    img.putalpha(img.getchannel("A").point(lambda v, a=a: int(v * a)))
    return img


INFO_FPS = 30
INFO_TRANS = {"push": "Сдвиг", "up": "Вверх", "fade": "Затухание", "zoom": "Зум", "cut": "Резкий", "dip": "Через чёрный", "flash": "Белая вспышка"}


class InfoScene:
    def __init__(self, sc, dur, W, H, theme="night", bg=None, icons=None, style="night", trans="push", prev_img=None,
                 capmode="karaoke", clock=None, t_off=0.0):
        self.W, self.H, self.dur = int(W), int(H), float(dur)
        self.T = theme_for(style, theme)
        self.trans, self.prev_img, self.TR = trans, prev_img, 0.32
        self.clock, self.t_off, self._clk = clock, float(t_off), {}
        self.overlay = []
        portrait = self.H >= self.W
        self.U = self.W / 720 if portrait else self.H / 720 * 0.9
        U = self.U
        self.bg = bg if bg is not None else make_bg(self.W, self.H, self.T)
        if portrait:
            box = (int(self.W * 0.06), int(self.H * 0.1), int(self.W * 0.88), int(self.H * 0.52))
        else:
            box = (int(self.W * 0.22), int(self.H * 0.1), int(self.W * 0.56), int(self.H * 0.64))
        self.cap_y = int(self.H * (0.66 if portrait else 0.78))
        v = dict(sc.get("visual") or {})
        if icons:
            v["_icons"] = icons
        self.cam = sc.get("cam") or "zoom_in"
        self.grade = sc.get("grade") or ""
        self._vig = {}
        self.fx = resolve_fx(sc, self.dur)
        v["_fx"] = self.fx
        v["_narr"] = sc.get("narration", "")
        if sc.get("pose") in INFO_POSES:
            v["pose"] = sc["pose"]
        fn = VISUALS.get(v.get("type"), vis_text)
        self.is_art = v.get("type") == "art"
        if self.is_art:
            ap = art_file(sc)
            try:
                if ap is None:
                    raise FileNotFoundError
                src_ = Image.open(ap).convert("RGB")
                k_ = max(self.W / src_.width, self.H / src_.height)
                src_ = src_.resize((max(self.W, int(src_.width * k_ + 0.5)), max(self.H, int(src_.height * k_ + 0.5))), Image.LANCZOS)
                l_, t_ = (src_.width - self.W) // 2, (src_.height - self.H) // 2
                self.bg = src_.crop((l_, t_, l_ + self.W, t_ + self.H))
            except Exception:
                self.bg = make_bg(self.W, self.H, self.T)
                self.is_art = False
                v = dict(v, type="text", title="Картинка ещё не нарисована")
                fn = vis_text
        try:
            self.sprites = fn(box, v, self.dur, U, self.T)
        except Exception:
            self.sprites = vis_text(box, {"title": v.get("title") or ""}, self.dur, U, self.T)
        mode = sc.get("anim") or "auto"
        if mode in SHAPE_ANIMS and mode != "none":
            for i_, sp_ in enumerate(self.sprites):
                if sp_.dyn is None and i_ > 0:
                    sp_.anim = mode
        self.label = None
        if (sc.get("label") or "").strip():
            self.label = Sprite(tag_sprite(sc["label"].strip().upper()[:34], self.W, self.H, U, self.T),
                                0, int(self.H * 0.035), 0.1, "fall", 0.45)
            self.label.x = (self.W - self.label.img.width) // 2
        self.overlay = []
        ytop = int(self.H * 0.016) + (int(46 * U) if clock else 0)
        if sc.get("chips"):
            self.overlay.append(Sprite(chips_sprite(sc["chips"], U, self.T), int(self.W * 0.04), ytop, 0.3, "fade", 0.4))
        pg = progress_sprite(sc.get("progress"), U, self.T) if sc.get("progress") else None
        if pg is not None:
            self.overlay.append(Sprite(pg, (self.W - pg.width) // 2, int(self.H * 0.01), 0.2, "fall", 0.4))
            if self.label:
                self.label.y += int(34 * U)
        if (sc.get("stamp") or "").strip():
            st_ = stamp_sprite(sc["stamp"].strip(), U, self.T)
            self.sprites.append(Sprite(st_, box[0] + (box[2] - st_.width) // 2, box[1] + int(box[3] * 0.7), 0.8, "pop", 0.35))
        if (sc.get("hud") or "").strip():
            self.hud = hud_sprite(sc["hud"].strip(), U, self.T, box[0] + box[2] - int(10 * U), box[1] + int(12 * U))
        else:
            self.hud = None
        hl = {re.sub(r"[^\wа-яё]", "", str(w).lower()) for w in (sc.get("hl") or []) if not str(w).startswith("!")}
        red = {re.sub(r"[^\wа-яё]", "", str(w).lower()) for w in (sc.get("hl") or []) if str(w).startswith("!")}
        self.chunks = []
        kara = capmode == "karaoke"
        sub = capmode == "sub"
        cine = capmode == "cine"
        if sub:
            self.cap_y = int(self.H * (0.80 if portrait else 0.86))
        for t0, t1, words in caption_chunks(sc.get("narration", ""), hl, self.dur, 4 if kara else (6 if sub else 3)):
            if cine:
                self.chunks.append((t0, t1, [caption_cine(words, self.W, self.H, U)], [t0]))
            elif sub:
                self.chunks.append((t0, t1, [caption_sub(words, self.W, self.H, U)], [t0]))
            elif kara:
                imgs = caption_karaoke(words, hl, self.W, U, self.T, red)
                self.chunks.append((t0, t1, imgs, word_times(words, t0, t1)))
            else:
                self.chunks.append((t0, t1, [caption_sprite(words, hl, self.W, self.H, U, self.T, red)], [t0]))
        if cine and self.chunks:
            self.cap_y = int(self.H * 0.54 - self.chunks[0][2][0].height / 2)
        # точка, к которой едет камера: первый живой герой, иначе центр рамки
        self.focus = ((box[0] + box[2] / 2) / self.W, (box[1] + box[3] * 0.55) / self.H)
        for sp_ in self.sprites:
            if sp_.dyn is not None and sp_.path is None and getattr(sp_, "img", None) is not None and sp_.anim == "rise":
                self.focus = ((sp_.x + sp_.img.width / 2) / self.W, (sp_.y + sp_.img.height * 0.4) / self.H)
                if str(v.get("say") or "").strip():
                    bb = bubble_sprite(str(v["say"]).strip()[:90], U, self.T)
                    bx_ = max(8, min(self.W - bb.width - 8, int(sp_.x + sp_.img.width * 0.6 - bb.width * 0.3)))
                    self.sprites.append(Sprite(bb, bx_, max(int(self.H * 0.08), int(sp_.y - bb.height - 6 * U)), 0.9, "pop", 0.35))
                break

    def _draw_clock(self, im, t):
        """Часы в углу: «23:40 · СВЯЗИ НЕТ». Минуты идут вместе с видео."""
        start, note = self.clock
        mins = int(start + (self.t_off + t) / 2.7)
        key = (mins, note)
        img = self._clk.get(key)
        if img is None:
            U = self.U
            size = 26 * U
            txt = "%02d:%02d" % ((mins // 60) % 24, mins % 60)
            tw_ = text_w(txt + " · ", size, False)
            p = Pen(int(tw_ + text_w(note, size, False) + 10 * U), int(44 * U))
            fill0 = cap_colors(self.T)[0]
            p.tx((2, 22 * U), txt + " · ", size, _mix(self.T["bg"], fill0, 0.7), "lm", heavy=False)
            p.tx((2 + tw_, 22 * U), note, size, self.T["red"], "lm", heavy=False)
            img = self._clk[key] = p.done()
        im.paste(img, (int(self.W * 0.04), int(self.H * 0.016)), img)

    def _draw(self, base, sp, t):
        lt = t - sp.t0
        if lt < 0:
            return
        p = min(1.0, lt / sp.dur) if sp.dur else 1.0
        e = 1 - (1 - p) ** 3
        if sp.anim == "pop":
            e = 1 - (1 - p) ** 3
        img = sp.dyn(lt) if sp.dyn else sp.img
        x, y = sp.x, sp.y
        if sp.path:
            dx_, dy_ = sp.path(lt)
            x += dx_
            y += dy_
        if sp.fl:
            y += int(math.sin(lt * 1.9 + sp.fl) * 3.5 * self.U)
        a = e if sp.anim in ("fade", "rise", "pop", "fall", "wipe", "slide_l", "slide_r", "shake", "flicker", "blink") else 1.0
        if sp.anim == "rise":
            y += int((1 - e) * self.H * 0.03)
        elif sp.anim == "fall":
            y -= int((1 - e) * self.H * 0.06)
        elif sp.anim == "slide_l":
            x -= int((1 - e) * self.W * 0.3)
        elif sp.anim == "slide_r":
            x += int((1 - e) * self.W * 0.3)
        elif sp.anim == "shake":
            x += int(math.sin(lt * 38) * 7 * self.U * max(0.0, 1 - lt / 1.6))
        elif sp.anim == "flicker":
            a *= 0.72 + 0.28 * math.sin(lt * 17) * math.sin(lt * 6.3)
        elif sp.anim == "blink":
            a *= 1.0 if math.sin(lt * 6) > -0.2 else 0.15
        elif sp.anim == "pop":
            s = 0.78 + 0.22 * e + 0.05 * math.sin(p * math.pi)
            w, h = max(1, int(img.width * s)), max(1, int(img.height * s))
            x += (img.width - w) // 2
            y += (img.height - h) // 2
            img = img.resize((w, h), Image.BILINEAR)
        elif sp.anim == "wipe":
            w = max(1, int(img.width * e))
            img = img.crop((0, 0, w, img.height))
            a = 1.0
        if sp.pulse:
            a *= 0.7 + 0.3 * math.sin(lt * 5)
        img = _alpha_img(img, a)
        base.paste(img, (x, y), img)

    GRADES = {"blue": ((40, 90, 255), 0.20, 0.55), "red": ((215, 20, 30), 0.30, 0.60), "gold": ((255, 185, 80), 0.16, 0.40),
              "green": ((30, 200, 120), 0.16, 0.45), "night": ((8, 16, 60), 0.38, 0.65), "dim": ((0, 0, 0), 0.30, 0.50)}

    def _apply_grade(self, im, gr, t):
        """Цветовая атмосфера кадра: оттенок, виньетка и лёгкая пульсация света."""
        spec = self.GRADES.get(gr)
        if not spec:
            return im
        col, a, vg = spec
        a = a * (1 + 0.08 * math.sin(t * 3.0))
        im = Image.blend(im, Image.new("RGB", im.size, col), a)
        m = self._vig.get(gr)
        if m is None:
            m = Image.radial_gradient("L").resize(im.size, Image.BILINEAR).point(lambda v: int(v * vg))
            self._vig[gr] = m
        return Image.composite(Image.new("RGB", im.size, (0, 0, 0)), im, m)

    def frame(self, t):
        W, H = self.W, self.H
        im = self.bg.copy()
        for sp in self.sprites:
            self._draw(im, sp, t)
        if self.hud:
            self._draw(im, self.hud, t)
        f_ = min(1.0, t / max(self.dur, 0.5))
        e_ = _ease(f_)
        cam = self.cam
        z, fx, fy = 1.0, 0.5, 0.4
        # камера всегда чуть дышит, даже когда «нет движения», и движется по плавной кривой
        drift = math.sin(t * 0.8) * 0.02
        if cam == "zoom_in":
            z, fx, fy = 1.0 + 0.09 * e_, 0.5 + drift, 0.4
        elif cam == "zoom_out":
            z, fx, fy = 1.1 - 0.09 * e_, 0.5 + drift, 0.4
        elif cam in ("pan_l", "pan_r"):
            z, fx = 1.1, ((0.85 - 0.7 * e_) if cam == "pan_l" else (0.15 + 0.7 * e_))
        elif cam == "push":
            z, fx, fy = 1.0 + 0.2 * e_, self.focus[0], self.focus[1]
        elif cam == "slow_in":
            z, fx, fy = 1.0 + 0.07 * f_, 0.5 + drift * 0.6, 0.42
        elif cam == "handheld":
            z = 1.07 + 0.03 * e_
            fx = 0.5 + 0.012 * math.sin(t * 3.1) + 0.008 * math.sin(t * 7.3)
            fy = 0.4 + 0.012 * math.sin(t * 2.3 + 1.0) + 0.006 * math.sin(t * 6.1)
        elif cam == "face_in":
            z, fx, fy = 1.0 + 0.32 * e_, 0.5 + drift * 0.4, 0.26
        elif cam == "tilt_up":
            z, fx, fy = 1.12, 0.5, 0.92 - 0.84 * e_
        elif cam == "tilt_down":
            z, fx, fy = 1.12, 0.5, 0.08 + 0.84 * e_
        elif cam == "shake":
            z, fx = 1.03, 0.5 + 0.18 * math.sin(t * 29) * max(0.0, 1 - t / 1.2)
        elif cam == "none":
            z, fx = 1.02, 0.5 + drift
        bright, flash, red = 1.0, 0.0, 0.0
        for e in self.fx:
            lt = t - e["t"]
            vis = e["vis"]
            if lt < 0 or not vis:
                continue
            if vis == "flash" and lt < 0.5:
                flash = max(flash, 0.9 * (1 - lt / 0.5) ** 2)
            elif vis == "zoom_hit" and lt < 0.4:
                z += 0.15 * (1 - lt / 0.4) ** 2
            elif vis == "shake" and lt < e["dur"]:
                z = max(z, 1.06)
                fx += 0.45 * math.sin(lt * 47) * (1 - lt / e["dur"])
            elif vis == "blackout" and lt < e["dur"]:
                d = e["dur"]
                if lt < 0.18:
                    b = 1 - 0.96 * lt / 0.18
                elif lt < d - 0.55:
                    b = 0.04
                else:
                    ph = (lt - (d - 0.55)) / 0.55
                    b = 0.04 + 0.96 * ph * (0.45 + 0.55 * (1 if math.sin(ph * 38) > 0 else 0))
                bright = min(bright, b)
            elif vis == "red_blink" and lt < e["dur"]:
                red = max(red, 0.34 * (1 if math.sin(lt * 9) > 0 else 0.1) * (1 - lt / e["dur"] * 0.5))
            elif vis == "flicker" and lt < e["dur"]:
                bright = min(bright, 1 - 0.75 * (1 if math.sin(lt * 31) * math.sin(lt * 13) > 0.35 else 0))
        if z > 1.001:
            cw, ch = W / z, H / z
            fx = max(0.0, min(1.0, fx))
            fy = max(0.0, min(1.0, fy))
            x0, y0 = (W - cw) * fx, (H - ch) * fy
            # дробное окно + бикубика: камера плывёт без дрожания пикселей
            im = im.transform((W, H), Image.EXTENT, (x0, y0, x0 + cw, y0 + ch), Image.BICUBIC)
        if self.grade:
            im = self._apply_grade(im, self.grade, t)
        if red > 0.01:
            im = Image.blend(im, Image.new("RGB", (W, H), "#d01818"), min(red, 0.5))
        if bright < 0.995:
            im = Image.blend(Image.new("RGB", (W, H), "#000000"), im, max(bright, 0.0))
        if flash > 0.01:
            im = Image.blend(im, Image.new("RGB", (W, H), "#ffffff"), min(flash, 1.0))
        if self.label:
            self._draw(im, self.label, t)
        for ci, (t0, t1, imgs, wts) in enumerate(self.chunks):
            if t0 <= t < t1 or (ci == len(self.chunks) - 1 and t >= t1 and t - t1 < 0.2):
                k = max(1, sum(1 for w_ in wts if w_ <= t))
                img = imgs[min(k, len(imgs)) - 1]
                lt = t - t0
                if 0 <= lt < 0.14:
                    q = lt / 0.14
                    s_ = 0.8 + 0.2 * (1 - (1 - q) ** 3) + 0.06 * math.sin(q * math.pi)
                    cw_, ch_ = max(1, int(img.width * s_)), max(1, int(img.height * s_))
                    img = img.resize((cw_, ch_), Image.BILINEAR)
                    im.paste(img, ((W - cw_) // 2, self.cap_y + (self.chunks[0][2][0].height - ch_) // 2), img)
                else:
                    im.paste(img, (0, self.cap_y), img)
                break
        for sp_o in self.overlay:
            self._draw(im, sp_o, t)
        if self.clock:
            self._draw_clock(im, t)
        if self.prev_img is not None and self.trans != "cut" and t < self.TR:
            k = _ease(t / self.TR)
            pv = self.prev_img
            if self.trans == "push":
                off = int(W * k)
                out = Image.new("RGB", (W, H), self.T["bg"])
                out.paste(pv, (-off, 0))
                out.paste(im, (W - off, 0))
                im = out
            elif self.trans == "up":
                off = int(H * k)
                out = Image.new("RGB", (W, H), self.T["bg"])
                out.paste(pv, (0, -off))
                out.paste(im, (0, H - off))
                im = out
            elif self.trans in ("dip", "flash"):
                mid = Image.new("RGB", (W, H), "#000000" if self.trans == "dip" else "#ffffff")
                im = Image.blend(pv, mid, k * 2) if k < 0.5 else Image.blend(mid, im, (k - 0.5) * 2)
            elif self.trans == "zoom":
                s_ = 1 + 0.35 * k
                zz = pv.resize((int(W * s_), int(H * s_)), Image.BILINEAR)
                zz = zz.crop(((zz.width - W) // 2, (zz.height - H) // 2, (zz.width + W) // 2, (zz.height + H) // 2))
                im = Image.blend(zz, im, k)
            else:
                im = Image.blend(pv, im, k)
        elif self.prev_img is None and t < 0.12:
            im = Image.blend(Image.new("RGB", (W, H), self.T["bg"]), im, t / 0.12)
        return im


# ================================================================ ИИ-РИСОВКА (картинки как в больших каналах)
INFO_STYLES["art"] = dict(name="ИИ-рисовка: картинки по описанию (OpenAI)", theme="night", mode="flat", fig="face",
                          note="Каждый кадр рисует ИИ в вашей рисовке, дальше наши камера, озвучка и субтитры")
ART_DEFAULT_STYLE = ("2D cartoon illustration, clean medium-weight outlines, flat soft shading, muted realistic palette "
                     "(olive, grey, warm beige), cinematic lighting, simple expressive faces, detailed interiors, "
                     "documentary storytelling look, 16:9 composition")
ART_DIR = [None]


def set_art_dir(folder):
    ART_DIR[0] = Path(folder) if folder else None


def art_file(sc):
    f = (sc.get("visual") or {}).get("file")
    if not f or ART_DIR[0] is None:
        return None
    p = ART_DIR[0] / f
    return p if p.exists() else None


def art_full_prompt(proj, sc, with_hero=True):
    art = proj.get("art") or {}
    style = (art.get("style") or ART_DEFAULT_STYLE).strip()
    hero = (art.get("hero") or "").strip()
    pr = str((sc.get("visual") or {}).get("prompt") or sc.get("narration") or "").strip()
    parts = [style]
    if hero and with_hero:
        parts.append("Recurring main character: " + hero)
    parts.append("Scene: " + pr)
    parts.append("No text, no captions, no watermark, no logos.")
    return ". ".join(x.rstrip(". ") for x in parts)


def art_size_for(proj):
    W, H = INFO_SIZES.get(proj.get("size"), (720, 1280))
    return "1024x1536" if H >= W else "1536x1024"


def gen_art_images(folder, proj, okey, log, only=None, force=False):
    """Рисует недостающие картинки кадров. only = номер кадра (с нуля), force = перерисовать."""
    folder = Path(folder)
    (folder / "art").mkdir(exist_ok=True)
    scenes = proj.get("scenes", [])
    todo = []
    for i, sc in enumerate(scenes):
        v = sc.get("visual") or {}
        if v.get("type") != "art" or (only is not None and i != only):
            continue
        rel = v.get("file") or f"art/{sc['id']}.png"
        if (folder / rel).exists() and not force:
            v["file"] = rel
            continue
        todo.append((i, sc, rel))
    if not todo:
        return 0
    client = OpenAI(api_key=okey)
    size = art_size_for(proj)
    art = proj.setdefault("art", {})
    ref = None
    if (art.get("hero") or "").strip():
        rp = folder / "art" / "hero_ref.png"
        if not rp.exists():
            log("Рисую эталон героя…")
            try:
                prm = (art.get("style") or ART_DEFAULT_STYLE) + ". Character reference portrait, waist-up, facing the " \
                      "camera, plain neutral background. " + art["hero"] + ". No text, no watermark."
                res = client.images.generate(model=IMAGE_MODEL, prompt=prm, size="1024x1024", quality=IMAGE_QUALITY, n=1)
                rp.write_bytes(base64.b64decode(res.data[0].b64_json))
                spend(IMAGE_PRICES.get((IMAGE_MODEL, IMAGE_QUALITY), 0.02) * 0.6, "образ героя")
            except Exception as e:
                log(f"Эталон героя не нарисовался ({str(e)[:90]}), рисую без него")
        if rp.exists():
            ref = rp
    done_n = [0]

    def one(item):
        i, sc, rel = item
        last = None
        for attempt in range(3):
            try:
                make_image(client, art_full_prompt(proj, sc), folder / rel, ref, log, size)
                sc["visual"]["file"] = rel
                done_n[0] += 1
                log(f"Картинка {done_n[0]} из {len(todo)} готова")
                return
            except Exception as e:
                last = e
                time.sleep(2 + attempt * 3)
        raise RuntimeError(f"Картинка кадра {i + 1} не нарисовалась: {str(last)[:200]}")
    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(one, todo))
    return len(todo)


def caption_sub(words, W, H, U):
    """Мелкие субтитры снизу как в видео-историях: белый текст с чёрной обводкой, 5-7 слов."""
    portrait = H >= W
    size = (W * 0.05) if portrait else (H * 0.046)
    txt = " ".join(words)
    lines = wrap_lines(txt, size, W * 0.86, True, 2)
    h = int(size * 1.35 * len(lines) + size * 0.6)
    p = Pen(W, h)
    for j, l_ in enumerate(lines):
        p.tx((W / 2, size * 0.45 + size * 1.3 * (j + 0.5)), l_, size, "#ffffff", "mm", stroke=max(2, size * 0.1), sfill="#000000")
    return p.done()


def caption_cine(words, W, H, U):
    """Кинематографичные подписи: мелкие светящиеся белые слова по центру, как в больших короткометражках."""
    portrait = H >= W
    size = max(16, int((W if portrait else H * 0.62) * 0.046))
    txt = " ".join(words).upper()
    lines = wrap_lines(txt, size, W * 0.8, True, 2)
    gap = size * 1.25
    h = int(size * 3.2 + gap * (len(lines) - 1))

    def draw(stroke):
        p = Pen(W, h)
        for j, l_ in enumerate(lines):
            y = h / 2 + (j - (len(lines) - 1) / 2.0) * gap
            if stroke:
                p.tx((W / 2, y), l_, size, "#ffffff", "mm", stroke=max(1, size * 0.05), sfill="#000000")
            else:
                p.tx((W / 2, y), l_, size, "#ffffff", "mm")
        return p.done().convert("RGBA")
    sharp, plain = draw(True), draw(False)
    glow = plain.filter(ImageFilter.GaussianBlur(max(2, size * 0.30)))
    streak = Image.new("RGBA", (W, h), (0, 0, 0, 0))
    ImageDraw.Draw(streak).ellipse((W * 0.16, h / 2 - 2, W * 0.84, h / 2 + 2), fill=(255, 255, 255, 80))
    streak = streak.filter(ImageFilter.GaussianBlur(3))
    return Image.alpha_composite(Image.alpha_composite(streak, glow), sharp)


def vis_art(box, v, dur, U, T):
    return []


VISUALS["art"] = vis_art


def claude_vision(api_key, system, text, jpg_paths, max_tokens=3000, what="разбор ролика"):
    client = anthropic.Anthropic(api_key=api_key)
    content = []
    for pth in jpg_paths:
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.b64encode(Path(pth).read_bytes()).decode()}})
    content.append({"type": "text", "text": text})
    msg = client.messages.create(model=CLAUDE_MODEL, max_tokens=max_tokens, system=system,
                                 messages=[{"role": "user", "content": content}])
    try:
        u = msg.usage
        spend(u.input_tokens * CLAUDE_IN_PER_TOKEN + u.output_tokens * CLAUDE_OUT_PER_TOKEN, what)
    except Exception:
        spend(0.08, what)
    return "".join(b.text for b in msg.content if b.type == "text").strip()


def reference_frames(src, outdir, log, n=12):
    """Кадры эталонного ролика: из файла, по ссылке (yt-dlp) или хотя бы обложки YouTube. Плюс субтитры, если есть."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    src = (src or "").strip().strip('"')
    transcript = ""
    vid = youtube_id(src)
    if vid:
        try:
            transcript = get_transcript(vid)[0][:6000]
        except Exception as e:
            log(f"Субтитры не получены ({str(e)[:70]})")
    video = None
    if src and Path(src).exists():
        video = Path(src)
    elif src.lower().startswith("http"):
        try:
            import yt_dlp
            log("Скачиваю ролик в низком качестве для просмотра…")
            opts = {"format": "worst[height>=360]/worst", "outtmpl": str(outdir / "ref.%(ext)s"), "quiet": True,
                    "no_warnings": True, "noplaylist": True, "max_filesize": 400 * 1024 * 1024}
            with yt_dlp.YoutubeDL(opts) as y:
                y.download([src])
            cand = sorted(outdir.glob("ref.*"))
            video = cand[0] if cand else None
        except Exception as e:
            log(f"Ролик не скачался ({str(e)[:90]})")
    jpgs = []
    if video is not None:
        try:
            dur = audio_duration(video)
            for k in range(n):
                t = dur * (k + 0.5) / n
                o = outdir / f"f{k:02d}.jpg"
                run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1",
                     "-vf", "scale=768:-2", "-q:v", "4", o])
                jpgs.append(o)
        except Exception as e:
            log(f"Кадры не вырезались ({str(e)[:90]})")
    if not jpgs and vid:
        log("Беру обложки ролика с YouTube (без скачивания).")
        for k, nm in enumerate(("maxresdefault", "1", "2", "3")):
            try:
                req = urllib.request.Request(f"https://img.youtube.com/vi/{vid}/{nm}.jpg", headers=BROWSER_UA)
                with urllib.request.urlopen(req, timeout=20) as r:
                    data = r.read()
                if len(data) > 3000:
                    o = outdir / f"t{k}.jpg"
                    o.write_bytes(data)
                    jpgs.append(o)
            except Exception:
                continue
    if not jpgs:
        raise RuntimeError("Не удалось получить кадры. Выберите файл ролика с компьютера кнопкой «Файл…» "
                           "или проверьте ссылку и интернет.")
    return jpgs, transcript


def analyze_reference_video(akey, src, lang_name, folder, log):
    """Claude смотрит кадры ролика и возвращает рисовку, героя, камеру и примерный новый сюжет."""
    jpgs, transcript = reference_frames(src, Path(folder) / "ref", log)
    log(f"Claude смотрит {len(jpgs)} кадров…")
    sysmsg = ("You are an art director and story editor for faceless narrated YouTube videos. You will see evenly spaced "
              "frames of a reference video. Return ONLY valid JSON, no markdown: "
              '{"style_name": str, "style_prompt": str, "hero_prompt": str, "palette": [5 hex colors], '
              '"format": "16:9" or "9:16", "captions": "sub" or "karaoke" or "block" or "cine", '
              '"cameras": [from zoom_in zoom_out pan_l pan_r push slow_in handheld face_in tilt_up tilt_down], "overlays": str, "pace": str, '
              '"title": str, "topic": str, "plot": str}. '
              "style_prompt: English, 40-80 words, a reusable image-generation style spec that reproduces the LOOK "
              "(medium, line weight, shading, palette, lighting, mood, composition, level of detail), with no character names "
              "and no story content. hero_prompt: English, 25-50 words, the look of the main recurring character (age, hair, "
              "outfit, colors) so an image model can draw him the same way every time; empty string if there is no recurring hero. "
              "captions: how the on-screen subtitles look (small bottom subtitles = sub). overlays: any infographics, "
              f"maps, text cards or UI seen, one sentence. plot: write an ORIGINAL new story brief in {lang_name}, 120-200 words, "
              "with the same genre, narrative viewpoint, pacing and structure as the reference but a different story "
              "(do not copy its plot, names or facts). title and topic are in " + lang_name + ".")
    user = "Reference video frames are attached in order." + (
        "\nTranscript excerpt (may be partial):\n" + transcript if transcript else "") + "\nAnalyze and return the JSON."
    data = None
    for _try in range(2):
        try:
            data = parse_json_text(claude_vision(akey, sysmsg + (" Use only plain ASCII double quotes for JSON syntax and never put double quotes inside values." if _try else ""),
                                                 user, jpgs, 3500))
            break
        except ValueError:
            if _try:
                raise RuntimeError("Claude вернул ответ не в том виде. Нажмите «Изучить ролик» ещё раз.")
            log("Ответ Claude не разобрался, пробую ещё раз…")
    out = {"style_name": str(data.get("style_name") or "")[:60],
           "style_prompt": str(data.get("style_prompt") or "").strip()[:700],
           "hero_prompt": str(data.get("hero_prompt") or "").strip()[:500],
           "format": "16:9" if str(data.get("format")) != "9:16" else "9:16",
           "captions": str(data.get("captions") or "sub") if str(data.get("captions")) in ("sub", "karaoke", "block", "cine") else "sub",
           "cameras": [c for c in (data.get("cameras") or []) if c in ("zoom_in", "zoom_out", "pan_l", "pan_r", "push", "slow_in", "handheld", "face_in", "tilt_up", "tilt_down")][:5],
           "overlays": str(data.get("overlays") or "")[:300], "pace": str(data.get("pace") or "")[:200],
           "title": str(data.get("title") or "")[:120], "topic": str(data.get("topic") or "")[:300],
           "plot": str(data.get("plot") or "").strip()[:2500]}
    if not out["style_prompt"]:
        raise ValueError("Claude не описал рисовку, попробуйте другой ролик")
    return out



def analyze_animation_reference(akey, src, folder, log):
    """Claude смотрит кадры ролика (файл или ссылка) и описывает его анимацию и монтаж словарём нашего 2D-движка."""
    jpgs, transcript = reference_frames(src, Path(folder) / "ref2d", log, n=16)
    log(f"Claude смотрит {len(jpgs)} кадров и разбирает анимации…")
    sysmsg = ("You are a director analysing a reference explainer/animation video from evenly spaced frames. Another AI will plan our own 2D cartoon "
              "scenes from narration using ONLY this vocabulary:\n" + anim2d.SPEC_HELP[:3600] + "\n\n"
              "Write DIRECTION NOTES in English, 150-300 words, plain text bullets (no JSON): (1) cast and staging: how many characters, positions, "
              "crowds, side characters; (2) emotions and gestures and when they happen; (3) cut rhythm in seconds and typical cut patterns "
              "(e.g. wide shot -> close reaction -> infographic card); (4) which of OUR elements/fx/backgrounds best reproduce the reference's "
              "infographics, panels, counters, maps, 3D-like moments, props, with their exact names from the vocabulary; (5) camera/shake/tilt "
              "habits; (6) colour mood of backgrounds. Describe the technique, never the reference's story, names or facts.")
    user = "Frames in order." + ("\nTranscript excerpt:\n" + transcript if transcript else "")
    return claude_vision(akey, sysmsg, user, jpgs, 1800, "разбор анимации").strip()[:2500]

# ---------------------------------------------------------------- сценарий от Claude
SHAPES_SPEC = """Drawing language for type "custom" (and for new object icons). "shapes" is a list of dicts drawn in a
square canvas 0..100 (x right, y down), later items on top. Kinds:
 {"k":"rect","x":,"y":,"w":,"h":,"r":corner,"c":fill,"o":outline,"ow":outline width}
 {"k":"circle","x":cx,"y":cy,"r":,"c":,"o":}   {"k":"ellipse","x":cx,"y":cy,"w":,"h":,"c":}
 {"k":"poly","pts":[[x,y],...],"c":}   {"k":"line","pts":[[x,y],...],"c":,"w":}
 {"k":"pie","x":cx,"y":cy,"r":,"a0":deg,"a1":deg,"c":}   {"k":"text","x":,"y":,"t":"word","s":size,"c":}
Colors: gold red blue green orange paper line dim panel skin white black gray lgray dgray brown wood yellow sky night
navy olive purple pink cream, or hex like "#336699" (8-digit hex adds alpha, "#f5e6a066" = soft glow).
Optional "d": 0..5 reveal order (items with the same d appear together; d=0 first), "a": animation of that group
(fade rise pop wipe fall slide_l slide_r flicker shake blink). Typical composition: background/ground (d=0),
main objects (d=1), people and details (d=2), warning accents or glow (d=3, a=flicker or blink).
People are faceless: circle head (skin) + rounded rect torso (navy/olive) + two leg rects. 15-40 shapes."""

INFO_SYSTEM = """You write scripts for faceless vertical YouTube survival-story videos made of flat 2D
infographic scenes (dark background, diagrams, faceless characters, big captions, calm narrator).
Return ONLY valid JSON, no markdown. All viewer-facing text (title, narration, label, visual text) is in {lang}.
Schema: {{"title": str, "description": str, "scenes": [{{"narration": str, "label": str,
 "hl": [str], "ambience": str, "fx": [{{"type": str, "word": int}}],
 "visual": {{"type": str, "title": str, "value": str, "items": [str]}}}}]}}
Narration: one or two SHORT sentences (6-18 words), concrete facts, numbers, a rule or a beat of the story.
It is read aloud and shown as captions. "hl" = 1-2 key words from the narration to highlight (gold; "!word" = red).
"label" = optional short heading tag like "2. STORES" or "RULE 3" (max 3 words), empty if none.
Visual types and how to fill them:
- building: cutaway of a tall building. value="21-40" floor range; items=["32: Mark","35: neighbor knocks"]
  (first item is the hero, gold; the others red).
- plan: floor plan. items=["Bathroom: water","Pantry: food, water","Room: bed, candle","Kitchen: box"] (up to 4 rooms,
  "Room: thing, thing").
- list: paper list. title="LIST", items=up to 12 short lines (revealed one by one).
- counter: huge animated number. value="38" or "0:01" or "-60°"; title=small caption above;
  items=["people in the trucks"] (unit line below).
- cards: 2-3 comparison cards. items=["+9°C | in the room","+13°C | in the tent"].
- scene: the hero in a setting. value one of: door, corridor, window, stairs, city, truck, room, road, store, aisle,
  street, parking, forest, roof, basement, bedroom, hallway, metro, farm, bunker, crane; items=roles of characters, e.g. ["hero","old man","kid"]; title=optional
  short sign text; optional "pose" in visual: idle talk walk run wave point scared (the hero acts it out; if omitted
  it is guessed from the narration).
- rule: a card for a numbered rule or tip. title="SILENCE", value="1" (shown as 01), items=["no light, no sound"] (one short
  subtitle = wide card; several lines = a paper sheet).
- gauge: a round dial with a needle (pressure, charge, temperature). value="15" (0-100, where the needle stops),
  title="PRESSURE", items=["PUMPS STOPPED"] (red pill under the dial).
- houses: a row of 6 houses at night. value="4" = how many switch their lights on one after another (time it with the
  narration), title=optional small tag like "COUNTRY VILLAGE".
- phone: a phone screen. value="lock" (clock + notifications: items=["Mom: where are you?"], title=optional alarm text), "chat"
  (items=chat lines, a line starting with ">" is the user's own reply), "call" (title=caller name, items=["incoming call"]),
  "alert" (title="EMERGENCY ALERT", items=[message text]).
- poster: a WANTED / dossier sheet with a portrait. title="WANTED", value=hero name (a saved hero or role), items=up to 4 facts;
  a last item starting with "!" becomes a red stamp ("!REWARD").
- choice: 2-3 portrait cards for a decision. title="WHO GOES FOR WATER?", items=["Name | trait", ...], value="2" = highlighted pick.
- map: a top-down map. items=["Artem@20,80","Forest@50,45","water@60,60,30,25","path:20,80;40,60;50,45"] (x,y in 0-100;
  the path is drawn as the narration goes). title=optional tag.
- bar: a level bar (strength, water, charge). value="0-100", title=label, items=[small caption].
- closeup: a big face of a hero for emotion. items=["hero"] (or a saved hero's name), pose=scared/talk/idle, title=optional tag.
- facade: front of an apartment building at night. value=how many windows are lit, items=["mark"] draws a red frame on a dark window.
- art: a full-frame ILLUSTRATION drawn by an image AI in the channel's art style (use only when the user chose the AI-art
  style; then most scenes are art). visual.prompt = English image prompt, 25-45 words: who is in the shot (describe the recurring hero
  the same way every time, e.g. "the teenage conscript"), the place, the action, camera angle (wide, medium, close-up, over the
  shoulder), lighting and mood. No text in the image. Vary the shots: wide establishing, medium, close-up of hands or face, objects.
In objects, put "!" before an item to cross it out with a red X ("!generator").
- chart: items=["10","14","22","40","61"] numbers; title; value=last point label.
- dots: counter of steps/days. value="12" (number), title="steps".
- text: a single punchy line in "title" (use for twists, 1-4 words).
- outro: last scene. title=channel name, items=["Want to know what happened next?"].
- objects: a grid of 2-9 icons by words. items=["candle","key","phone","elevator"] (known: candle water tent bed food key
  tool flashlight backpack radio battery phone clock elevator door car house tree fire snow map rope blanket lamp medkit
  knife matches thermometer sun moon lock bell stairs box drop person heart skull arrow; other words get a "?" box).
- custom: ANY picture drawn from shapes (use when no other type fits: a stuck elevator, a frozen window, a truck on
  a road...). visual={{"type":"custom","title":"","shapes":[...]}}. {shapes_spec}
Optional per scene: "hud" = a small timer/day chip in the corner, e.g. "0:59" or "DAY 3" (only where time matters).
Other optional per-scene fields: "chips" = up to 4 small status pills at the top, e.g. ["WATER: 0","!ALIVE: 18"] ("!" = red);
"progress" = step dots like "2/4"; "stamp" = a slanted red stamp over the picture, e.g. "DO NOT GO OUT" (use rarely, for a rule or a twist);
visual.say = a speech bubble text from the hero in a scene visual (max ~8 words).
In "hl" prefix a word with "!" to show it in red (danger words), other words show in gold.
Rules: exactly {n} scenes. Scene 1 is a hook with a number or a threat. Rising tension. Alternate visual types,
never the same type three times in a row, use "scene" for story beats and diagrams for rules and facts.
The last scene is type outro with a teaser for the next part (or a finale if this is the last part).
The narration across scenes must flow as one continuous story with a single faceless hero.
{fx_doc}
{extra}"""


def info_fx_doc():
    eff = "; ".join(f"{k} ({v['ru']})" for k, v in INFO_EFFECTS.items())
    extra_names = [n for n in info_sound_names() if n not in INFO_EFFECTS]
    own = (" The user's own sound files, also usable as types: " + ", ".join(extra_names) + ".") if extra_names else ""
    return ("Sounds and screen effects: every scene may have \"ambience\" (a quiet loop under the voice, one of: "
            + ", ".join(k for k in INFO_AMBIENCE if k) + " or empty) and \"fx\", a list of 0-3 timed events. "
            "\"word\" is the 1-based number of the narration word at which the effect fires, so the sound lands "
            "exactly when that word is spoken (a knock on the word \"knocks\"). Event types: " + eff + "." + own +
            " Rules for fx: only what is truly in the narration or on the picture; door_open/door_close/door_knock only in "
            "scenes whose visual is type scene with value door; blackout for a power cut or lights going out; "
            "red_blink for alarms; zoom_hit for a shock or twist; do not put effects in every scene (about half of "
            "the scenes have none), never more than 3 per scene.")


def ai_info_fx(akey, scenes):
    """Claude расставляет звуки и эффекты по времени для всех сцен."""
    sysmsg = ("You are a sound designer for faceless vertical survival videos. Return ONLY valid JSON "
              '{"scenes": [{"i": int, "ambience": str, "fx": [{"type": str, "word": int}]}]}. ' + info_fx_doc())
    rows = []
    for i, sc in enumerate(scenes):
        words = " ".join(f"{k}:{w}" for k, w in enumerate(sc["narration"].split(), 1))
        v = sc["visual"]
        rows.append(f"[{i}] visual={v['type']}{'/' + v['value'] if v['type'] == 'scene' else ''} words: {words}")
    data = parse_json_text(claude_text(akey, sysmsg, "Scenes:\n" + "\n".join(rows) + "\nPlace sounds and effects.",
                                       8000, "звуки по кадрам"))
    out = {}
    for r in data.get("scenes", []):
        try:
            out[int(r.get("i"))] = (str(r.get("ambience") or "").strip().lower()[:16], sanitize_fx(r.get("fx")))
        except Exception:
            continue
    return out


def gen_info_script(akey, topic, n, lang_name, part=1, parts=1, brand="", extra="", style="flat", cast=None):
    st = INFO_STYLES.get(style) or INFO_STYLES["flat"]
    extra = (extra + f"\nDrawing style of the video: {st['name']} ({st['note']}). Characters are drawn by code as "
             + ("simple faceless figures." if st["fig"] == "block" else "cute figures with faces or stickmen, acting out poses.")
             + " Prefer scene visuals with a clear setting for story beats; use rule cards for rules.").strip()
    if style == "art":
        extra += ("\nART MODE: this video is a sequence of full-frame AI illustrations with a calm second-person or third-person "
                  "narration. Use visual type \"art\" for almost every scene (visual.prompt as described); you may use text, counter, "
                  "rule or list for a few emphasis beats and outro for the last scene. Set \"cam\" per scene, alternating "
                  "zoom_in, pan_r, zoom_out, pan_l. Narration chunks of 12-28 words work well. Keep the same hero description in every prompt.")
        extra += ("\nCINEMATIC DIRECTION: give every scene a \"grade\" (color atmosphere): blue = glowing screen or lonely night, red = panic or failure, "
                  "gold = warmth, hope, success, green = a win or money, night = dark worry, dim = sadness; leave empty for neutral. Choose \"cam\" "
                  "from zoom_in, zoom_out, slow_in (quiet dolly), handheld (stress), face_in (emotional close-up), tilt_up, tilt_down, pan_l, pan_r. "
                  "Build an emotional arc: calm start, a problem, a low point, a helper or idea, a win, a warm finish. Vary the shots: extreme close-up "
                  "of eyes, over-the-shoulder, wide establishing, high angle. In every visual.prompt name the shot type, the lighting and the character's "
                  "emotion. Use short narration lines of 4-12 words and let some scenes breathe with only a few words.")
    cd = cast_doc(cast)
    if cd and style != "art":
        extra += ("\nRECURRING HEROES of this channel (saved characters, always drawn the same way). Use them as the "
                  "story's cast: put their exact names in scene `items` (e.g. items: [\"Артём\", \"old\"]) and mention them by name in the narration. "
                  "Do not invent other named main characters.\n" + cd)
    sysmsg = INFO_SYSTEM.format(lang=lang_name, n=n, extra=extra, shapes_spec=SHAPES_SPEC, fx_doc=info_fx_doc())
    where = ("This is a standalone video." if parts <= 1 else
             f"This is part {part} of {parts} of a series; " +
             ("it ends on a cliffhanger." if part < parts else "this is the finale, resolve the story."))
    user = (f"Topic / situation: {topic}\n{where}\nChannel name for the outro: {brand or 'SURVIVAL'}\n"
            f"Write the {n} scenes now.")
    data = parse_json_text(claude_text(akey, sysmsg, user, 9000, "сценарий инфо-видео"))
    scenes = [norm_info_scene(s) for s in data.get("scenes", []) if isinstance(s, dict)]
    if not scenes:
        raise ValueError("Claude не вернул сцены, попробуйте ещё раз")
    return {"title": str(data.get("title", ""))[:120], "description": str(data.get("description", "")),
            "scenes": scenes}


def norm_info_scene(s):
    v = s.get("visual") if isinstance(s.get("visual"), dict) else {}
    typ = str(v.get("type", "text")).strip().lower()
    if typ not in INFO_TYPES:
        typ = "text"
    items = v.get("items") or []
    if isinstance(items, str):
        items = [x for x in items.splitlines() if x.strip()]
    return {"id": uuid.uuid4().hex[:8], "narration": str(s.get("narration", "")).strip(),
            "label": str(s.get("label", "") or "").strip()[:34],
            "hl": [str(x) for x in (s.get("hl") or [])][:3],
            "visual": {"type": typ, "title": str(v.get("title", "") or "")[:60],
                       "value": str(v.get("value", "") or "")[:40],
                       "items": [str(x)[:70] for x in items][:12],
                       **({"shapes": sanitize_shapes(v.get("shapes"))} if typ == "custom" else {}),
                       **({"pose": str(v.get("pose"))} if str(v.get("pose")) in INFO_POSES else {}),
                       **({"prompt": str(v.get("prompt") or (items[0] if items else ""))[:500]} if typ == "art" else {}),
                       **({"say": str(v.get("say"))[:90]} if str(v.get("say") or "").strip() else {})},
            "hud": str(s.get("hud") or "").strip()[:18],
            "chips": [str(c)[:22] for c in (s.get("chips") or [])][:4] if isinstance(s.get("chips"), list) else [],
            "progress": str(s.get("progress") or "")[:8], "stamp": str(s.get("stamp") or "").strip()[:40],
            "anim": str(s.get("anim") or "auto"), "cam": str(s.get("cam") or "zoom_in"),
            "grade": str(s.get("grade") or "") if str(s.get("grade") or "") in ("blue", "red", "gold", "green", "night", "dim") else "",
            "fx": sanitize_fx(s.get("fx")), "ambience": str(s.get("ambience") or "").strip().lower()[:16],
            "audio_dirty": True}


def _info_types_doc():
    doc = INFO_SYSTEM.split("Visual types and how to fill them:")[1].split("Rules:")[0]
    return doc.format(shapes_spec=SHAPES_SPEC, lang="", n=0, extra="", fx_doc="")


def ai_info_visual(akey, request, scene, lang_name):
    """Claude переделывает рисунок одного кадра по просьбе пользователя (на любом языке)."""
    sysmsg = ("You redraw ONE frame of a faceless vertical YouTube survival video made of flat 2D infographics "
              "(dark background, diagrams, faceless characters). Return ONLY valid JSON: "
              '{"visual": {"type": str, "title": str, "value": str, "items": [str], "shapes": [..optional..]}, '
              '"label": str}. Text shown on the picture is written in ' + lang_name + ". "
              "Pick the type that fits the request best; for anything unusual use type custom with shapes.\n"
              "Visual types and how to fill them:" + _info_types_doc())
    user = (f"Narration of this frame: {scene.get('narration', '')}\n"
            f"Current visual (JSON): {json.dumps(scene.get('visual', {}), ensure_ascii=False)[:1500]}\n"
            f"Current label: {scene.get('label', '')}\n\nWhat the user wants to see: {request}")
    data = parse_json_text(claude_text(akey, sysmsg, user, 6000, "рисунок кадра"))
    new = norm_info_scene({"narration": scene.get("narration", ""), "label": data.get("label", scene.get("label", "")),
                           "visual": data.get("visual") or {}})
    return new["visual"], new["label"]


def ai_draw_icons(akey, words):
    """Claude рисует значки и придумывает звук для слов, которых нет во встроенной библиотеке."""
    sysmsg = ("You make tiny flat icons AND a short sound effect recipe for objects in a dark-background "
              "infographic video. Return ONLY valid JSON "
              '{"icons": {"<word exactly as given>": [shapes...]}, "sounds": {"<word>": {"kind": "tone|sweep|click|noise|pulse", '
              '"f": Hz, "f2": Hz, "dur": seconds, "decay": 0-300, "lp": Hz, "hp": Hz, "noise": "white|pink|brown", '
              '"period": seconds, "n": repeats, "gap": seconds, "vol": 0.1-1}}}. '
              "Sound recipes: tone = decaying sine (bells, dings, beeps), sweep = sine gliding f to f2 (whoosh, "
              "sirens, power-down), click = very short tick (clocks, switches, locks), noise = filtered noise burst "
              "(wind, steam, water, rustle, static; use lp/hp), pulse = gated tone (alarms, phone rings). "
              "Pick what the real object sounds like; use n and gap for repeats (a clock ticks n=4 gap=0.5). "
              "If an object is silent, leave it out of sounds. " + SHAPES_SPEC)
    data = parse_json_text(claude_text(akey, sysmsg, "Objects: " + "; ".join(words), 8000, "значки и звуки"))
    icons, sounds = {}, {}
    for w, shp in (data.get("icons") or {}).items():
        sh = sanitize_shapes(shp)
        if sh:
            icons[str(w).strip().lower()] = sh
    for w, sp in (data.get("sounds") or {}).items():
        sp2 = sanitize_spec(sp)
        if sp2:
            sounds[str(w).strip().lower()] = sp2
    return icons, sounds


def ai_info_phrases(akey, items, lang_name):
    """Для каждой фразы Claude подбирает свой по смыслу рисунок. items: [{'narration','context'}]."""
    sysmsg = ("You design frames for a faceless vertical YouTube survival video made of flat 2D infographics. "
              "Each PHRASE of the narrator gets its OWN frame whose picture shows exactly what that phrase says "
              "(a number -> counter, a place -> building or plan, an object -> objects or custom drawing, a "
              "person doing something -> scene). Neighbouring frames must differ in look. Text on pictures is in "
              + lang_name + '. Return ONLY valid JSON {"frames": [{"i": int, "label": str, "ambience": str, '
              '"fx": [{"type": str, "word": int}], "visual": {"type": str, "title": str, "value": str, "items": [str], '
              '"shapes": [..optional..]}}]} with one entry per phrase, same order.\n'
              "Visual types and how to fill them:" + _info_types_doc() + "\n" + info_fx_doc())
    rows = "\n".join(f"[{i}] phrase: {it['narration']}\n    story context: {it.get('context', '')[:300]}"
                      for i, it in enumerate(items))
    data = parse_json_text(claude_text(akey, sysmsg, rows, 9000, "кадры по фразам"))
    out = {}
    for fr in data.get("frames", []):
        try:
            i = int(fr.get("i"))
        except Exception:
            continue
        n = norm_info_scene({"narration": items[i]["narration"], "label": fr.get("label", ""),
                             "visual": fr.get("visual") or {}, "fx": fr.get("fx"),
                             "ambience": fr.get("ambience")})
        out[i] = n
    return out


def split_phrases(text, min_words=1):
    parts = [x.strip() for x in re.split(r"(?<=[.!?…])\s+", " ".join(str(text).split())) if x.strip()]
    merged = []
    for x in parts:
        if merged and len(x.split()) < 2:
            merged[-1] += " " + x
        else:
            merged.append(x)
    return merged


# ---------------------------------------------------------------- озвучка и сборка
INFO_ANIMS = {"auto": "Авто", "fade": "Плавно", "rise": "Снизу", "pop": "Всплыть", "fall": "Сверху",
              "slide_l": "Слева", "slide_r": "Справа", "wipe": "Проявить", "flicker": "Мерцать",
              "shake": "Тряска", "blink": "Мигать"}
INFO_CAMS = {"zoom_in": "Наезд", "zoom_out": "Отъезд", "push": "Наезд на героя", "pan_l": "Панорама влево", "pan_r": "Панорама вправо",
             "slow_in": "Медленный наезд (кино)", "handheld": "С рук, дрожит (стресс)", "face_in": "На лицо (крупный план)",
             "tilt_up": "Наклон вверх", "tilt_down": "Наклон вниз", "shake": "Дрожь", "none": "Без движения"}
INFO_GRADES = {"": "Нет", "blue": "Синий свет экрана", "red": "Красная тревога", "gold": "Тёплое золото (надежда)",
               "green": "Зелёный успех", "night": "Тёмная ночь", "dim": "Тускло, грустно"}
INFO_SIZES = {"9:16 · 720p (черновик)": (720, 1280), "9:16 · 1080p": (1080, 1920),
              "16:9 · 1080p": (1920, 1080)}


def info_scene_dur(audio):
    return max(1.8, audio + 0.45)


def parse_clock(start, note):
    """«23:40» + подпись -> (минуты от полуночи, подпись) или None, если часы не нужны."""
    m = re.match(r"^\s*(\d{1,2})[:.](\d{2})\s*$", str(start or ""))
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2)), str(note or "").strip().upper()[:24]


VOICE_POLISH = ("highpass=f=75,acompressor=threshold=0.09:ratio=3.5:attack=8:release=90:makeup=2,"
                "equalizer=f=150:t=q:w=1:g=2.5,equalizer=f=3200:t=q:w=1.2:g=2.5,alimiter=limit=0.95,"
                "loudnorm=I=-15:TP=-1.2:LRA=6")


def level_voice(mp3, polish=True):
    """Выравнивает громкость и тембр записи под единый уровень, чтобы кадры звучали одинаково.
    Студийная обработка добавляет плотность и разборчивость, как у дикторов в популярных видео."""
    mp3 = Path(mp3)
    tmp = mp3.with_name(mp3.stem + "_n.mp3")
    try:
        run(["ffmpeg", "-y", "-i", mp3, "-af", VOICE_POLISH if polish else "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=7",
             "-ar", "44100",
             "-c:a", "libmp3lame", "-b:a", "192k", tmp])
        tmp.replace(mp3)
    except Exception:
        if tmp.exists():
            tmp.unlink()


def info_voice(sc, folder, voice, okey, log, tune="", polish=True):
    mp3 = Path(folder) / "audio" / f"{sc['id']}.mp3"
    mp3.parent.mkdir(parents=True, exist_ok=True)
    if sc.get("audio_dirty") or not mp3.exists() or sc.get("voice_key") != f"{voice}|{tune}|v3{int(bool(polish))}":
        make_voice(sc["narration"], voice, mp3, okey, log, tune, strict=True)
        level_voice(mp3, polish)
        sc["audio_dirty"] = False
        sc["voice_key"] = f"{voice}|{tune}|v3{int(bool(polish))}"
    return mp3


def info_voices_all(folder, proj, voice, okey, log):
    """Озвучивает все сцены (по 3 сразу). У каждой сцены может быть свой голос, тип и темп."""
    scenes = proj["scenes"]
    done = [0]

    def one(sc):
        mp3 = info_voice(sc, folder, sc.get("voice") or voice, okey, log, info_scene_tune(sc, proj),
                         proj.get("polish", True))
        done[0] += 1
        log(f"Озвучено {done[0]} из {len(scenes)}")
        return mp3
    with ThreadPoolExecutor(3) as ex:
        return list(ex.map(one, scenes))


def render_info_video(folder, proj, voice, okey, log, tune="", music=None, music_vol=0.12, akey=None):
    folder = Path(folder)
    register_cast(proj.get("cast") if proj.get("cast") is not None else load_heroes())
    set_art_dir(folder)
    if any((sc.get("visual") or {}).get("type") == "art" for sc in proj.get("scenes", [])):
        if not okey:
            raise RuntimeError("Для ИИ-картинок нужен ключ OpenAI («Ключи API»).")
        gen_art_images(folder, proj, okey, log)
    W, H = INFO_SIZES.get(proj.get("size"), (720, 1280))
    theme = proj.get("theme", "night")
    style = proj.get("style") or "night"
    trans = proj.get("trans") or "push"
    bg = make_bg(W, H, theme_for(style, theme))
    prev_img = None
    capmode = proj.get("capmode") or "karaoke"
    clk = parse_clock(proj.get("clock"), proj.get("clock_note"))
    t_off = 0.0
    parts = []
    scenes = proj["scenes"]
    (folder / "clips").mkdir(exist_ok=True)
    log("Озвучиваю сцены…")
    cartoon = style == "cartoon"
    cast_c = (proj.get("cast") if proj.get("cast") is not None else load_heroes()) if cartoon else None
    if cartoon:
        if anim2d is None:
            raise RuntimeError("Не найден модуль anim2d.py рядом с программой")
        trans = "cut"
        mp3s = cartoon_voices_all(folder, proj, voice, okey, log, cast_c)
        anim2d.reset_names()
        specs_c = info_plan_2d(proj, cast_c, akey, log)
        vert_c = H >= W
        if proj.get("aibg"):
            log("ИИ рисует фоны под действие…")
            ai_backgrounds(folder, specs_c, okey, log, vert_c, [plain_text(x['narration'], cast_c) or x['narration'] for x in proj['scenes']])
    else:
        mp3s = info_voices_all(folder, proj, voice, okey, log)
    for k, (sc, mp3) in enumerate(zip(scenes, mp3s), 1):
        dur = max(0.9, audio_duration(mp3) + 0.04) if cartoon else info_scene_dur(audio_duration(mp3))
        log(f"Сцена {k} из {len(scenes)}: звуки и кадры ({dur:.1f} с)…")
        fxs = info_all_events(sc, dur, proj)
        audio_in = info_scene_mix(folder, sc, mp3, dur, k, fxs, proj.get("sounds", True))
        if cartoon:
            import zlib
            spec_c = dict(specs_c[k - 1])
            spec_c["talkwin"] = sc.get("talkwin") or None
            rw, rh = anim2d.frame_size(vert_c)
            env_c = anim2d.Envelope(mp3) if anim2d._any_talk(spec_c) else None
            cs_ = anim2d.build_scene(spec_c, rw, rh, dur, env_c, zlib.crc32(sc["id"].encode()) % 997)
            s = CartoonInfoScene(sc, dur, W, H, cs_, cast_c, theme=theme, icons=proj.get("icons"), style=style, trans="cut",
                                 prev_img=None, capmode=capmode, clock=clk, t_off=t_off)
        else:
            s = InfoScene(sc, dur, W, H, theme, bg, proj.get("icons"), style, trans, prev_img, capmode, clk, t_off)
        t_off += dur
        out = folder / "clips" / f"{k:03d}.mp4"
        n = int(round(dur * INFO_FPS))
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-nostats", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(INFO_FPS), "-i", "-",
               "-i", str(audio_in), "-af", "apad,aresample=44100", "-t", f"{dur:.3f}", "-c:v", "libx264",
               "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
               "-ac", "2", str(out)]
        pr = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            last = None
            for i in range(n):
                last = s.frame(i / float(INFO_FPS))
                pr.stdin.write(last.tobytes())
            prev_img = last
            pr.stdin.close()
            err = pr.stderr.read()
            pr.wait()
        except BrokenPipeError:
            err = pr.stderr.read()
            pr.wait()
        if pr.returncode != 0:
            raise RuntimeError("FFmpeg не собрал сцену:\n" + err.decode("utf-8", "ignore")[-800:])
        parts.append(out)
    lst = folder / "clips" / "list.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    final = folder / "info_video.mp4"
    if music and Path(music).exists():
        tmp = folder / "clips" / "joined.mp4"
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", tmp])
        run(["ffmpeg", "-y", "-i", tmp, "-stream_loop", "-1", "-i", music, "-filter_complex",
             f"[1:a]volume={music_vol}[m];[0:a][m]amix=inputs=2:duration=first:dropout_transition=0[a]",
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", final])
    else:
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", final])
    return final




# ================================================================ ПЕРСОНАЖИ: голоса, цвета, шапки
CHAR_COLORS = {"синий": "#2F6FDE", "оранжевый": "#F5A623", "бирюзовый": "#1FB5A0", "розовый": "#E0508B",
               "фиолетовый": "#7B57D6", "красный": "#D9473F", "зелёный": "#4CAF50", "серый": "#8A93A5"}
CHAR_HATS = {"нет": "", "кепка": "cap", "шапка": "beanie", "панама": "bucket", "причёска": "hair"}
CHAR_TONES = {"обычный": 0, "чуть выше": 14, "выше": 24, "чуть ниже": -14, "ниже": -24}
CHAR_HAT_COLORS = {"жёлтый": "#F2C230", "красный": "#D9473F", "синий": "#2F6FDE", "коричневый": "#6B3F22",
                   "белый": "#F2F2F2", "чёрный": "#202020"}
CHAR_STYLE_LABELS = {"как у всех": ""}
CHAR_SKINS = {"как в рисовке": "", "светлая": "#F8D6BA", "тёплая": "#ECBE96", "смуглая": "#C68C64", "тёмная": "#82583E", "зеленоватая": "#AAD296"}
CHAR_ACCS = {"нет": "", "очки": "glasses", "шарф": "scarf"}
CHAR_OUTFITS = {"как есть (без формы)": ""}
if anim2d is not None and hasattr(anim2d, "OUTFITS"):
    for _k, _v in anim2d.OUTFITS.items():
        if _k != "civil":
            CHAR_OUTFITS[_v[0]] = _k
SCENE_OUTFITS = {"как в сценарии": ""}
SCENE_OUTFITS.update({k: v for k, v in CHAR_OUTFITS.items() if v})
SCENE_OUTFITS["Гражданская (снять форму)"] = "civil"
SCENE_POSES = {"как в сценарии": "", "стоит": "stand", "сидит": "sit", "лежит на кровати": "lie", "за рулём": "drive"}
SCENE_SEATS = {"по умолчанию": ""}
SCENE_SEATS.update({"диван": "sofa", "кресло": "armchair", "стул": "chair", "за столом (ноутбук)": "desk", "скамейка": "bench",
                    "на кровати (сидит)": "bed", "пассажир в машине": "passenger"})
SCENE_POVS = {"нет": "", "из машины (за рулём)": "drive", "лёжа в кровати с телефоном": "bed", "телефон в руках": "phone", "велосипед": "bike"}
if anim2d is not None:
    for _k, _v in anim2d.CHAR_STYLES.items():
        CHAR_STYLE_LABELS[_v] = _k
INFO_CS_LABELS = {"Как в рисовке по умолчанию": ""}
if anim2d is not None:
    for _k, _v in anim2d.CHAR_STYLES.items():
        INFO_CS_LABELS[_v] = _k
_NOT_NAMES = ("диктор", "рассказчик", "narrator", "правило", "шаг", "этаж", "итого", "вывод", "важно", "внимание", "note", "tip", "совет")


def detect_speakers(scenes):
    """Имена героев из строк «Имя: реплика» во всём сценарии."""
    names = []
    for sc in scenes or []:
        for line in str(sc.get("narration", "")).splitlines():
            for m in re.finditer(r"(?:^|(?<=[.!?…»”\"]\s))\s*([A-ZА-ЯЁ][\w\-ёЁ]{1,20}(?:\s[A-ZА-ЯЁ][\w\-ёЁ]{1,20})?)\s*[:：]\s*\S", line):
                nm = m.group(1).strip()
                low = nm.lower()
                if any(low.startswith(x) for x in _NOT_NAMES):
                    continue
                if low not in {n.lower() for n in names}:
                    names.append(nm)
    return names


def guess_female(name):
    n = name.strip().lower()
    if n in ("никита", "илья", "саша", "женя", "миша", "данила", "кузьма", "фома", "лука"):
        return n in ("саша", "женя") and False
    return n.endswith(("а", "я", "ия", "a", "ya"))


def merge_detected(proj, cast, lang_label, narrator_voice):
    """Добавляет в список персонажей тех, кто говорит в сценарии, и подбирает им разные голоса."""
    out = [dict(h) for h in cast or []]
    have = {str(h.get("name", "")).strip().lower() for h in out}
    used = [h.get("voice") for h in out if h.get("voice")] + [narrator_voice]
    k = 0
    for nm in detect_speakers(proj.get("scenes", [])):
        if nm.lower() in have:
            continue
        fem = guess_female(nm)
        v = None
        for j in range(12):
            cand = auto_voice(lang_label, "female" if fem else "male", narrator_voice, k + j)
            if cand not in used:
                v = cand
                break
        v = v or auto_voice(lang_label, "female" if fem else "male", narrator_voice, k)
        k += 1
        dup = used.count(v)
        ent = {"name": nm, "voice": v, "base": "woman" if fem else "hero", "enabled": True, "auto": True}
        if dup:            # голос уже занят: тот же голос, но выше или ниже, чтобы герои звучали по-разному
            ent["pitch_off"] = [14, -14, 24, -24][(dup - 1) % 4]
        out.append(ent)
        used.append(v)
        have.add(nm.lower())
    return out



def ai_backgrounds(folder, specs, okey, log, vertical=False, texts=None):
    """Рисует фоны под действие (OpenAI) для всех описаний bgprompt и записывает путь в bgfile. Одинаковые описания рисуются один раз."""
    import hashlib
    if not okey:
        raise RuntimeError("Для ИИ-фонов нужен ключ OpenAI (окно «Ключи API»)")
    d = Path(folder) / "bg"
    d.mkdir(parents=True, exist_ok=True)
    size = "1024x1536" if vertical else "1536x1024"
    jobs = {}
    for i, sp in enumerate(specs):
        if texts and not anim2d.bg_prompts(sp) and (sp.get("heroes") or sp.get("cuts") or sp.get("elements") or sp.get("els") or True):
            cs = [c for c in (sp.get("cuts") or [])]
            if not cs and texts[i].strip():
                sp["bgprompt"] = "place and action of this story moment: " + texts[i].strip()[:160]
        for c in anim2d.bg_prompts(sp):
            key = hashlib.md5((c["bgprompt"] + size).encode("utf-8")).hexdigest()[:16]
            p = d / f"{key}.png"
            c["bgfile"] = str(p)
            if not p.exists():
                jobs[key] = (c["bgprompt"], p)
    if not jobs:
        return 0
    client = OpenAI(api_key=okey)
    done = [0]

    def one(item):
        prompt, p = item
        full = ("2D flat vector illustration, soft muted colors, clean simple shapes, gentle depth of field, background plate only: " + prompt +
                ". Empty location, no people, no characters, no text, no logos, no watermark. Open free space in the middle of the frame.")
        last = None
        for _ in range(3):
            try:
                make_image(client, full, p, None, log, size)
                done[0] += 1
                log(f"ИИ-фон {done[0]} из {len(jobs)} готов")
                return
            except Exception as e:
                last = e
                time.sleep(2)
        log(f"ИИ-фон не нарисовался ({str(last)[:90]}), будет обычный фон")
        for sp in specs:
            for c in anim2d.bg_prompts(sp):
                if c.get("bgfile") == str(p):
                    c.pop("bgfile", None)
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, list(jobs.values())))
    return len(jobs)

# ================================================================ ИНФО-ВИДЕО: 2D-МУЛЬТФИЛЬМ (герои говорят, нарезка кадров, без пауз)
INFO_STYLES["cartoon"] = dict(name="2D-мультфильм: герои говорят, нарезка кадров (бесплатно)", theme="night", mode="flat", fig="face",
                              note="Герои с эмоциями, жестами и ртом под озвучку, диктор и герои разными голосами, "
                                   "смена кадра каждые 3-4 секунды, без пауз между сценами")
CARTOON_HINT = ("\nCARTOON MODE: write the narration as a lively dialogue-driven story. Use the narrator for facts and let the heroes speak short "
                "lines in the form 'HeroName: line' (heroes only from the cast list), 1-3 lines per scene where it fits. Short punchy sentences, "
                "each scene 2-4 sentences. No empty pauses.")


def trim_tail_silence(mp3):
    mp3 = Path(mp3)
    tmp = mp3.with_name(mp3.stem + "_t.mp3")
    try:
        run(["ffmpeg", "-y", "-i", mp3, "-af",
             "areverse,silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.04,areverse",
             "-c:a", "libmp3lame", "-b:a", "192k", tmp])
        if tmp.exists() and audio_duration(tmp) > 0.3:
            tmp.replace(mp3)
    except Exception:
        pass
    if tmp.exists():
        tmp.unlink()


def cartoon_voice(sc, folder, voice, okey, log, tune, polish, cast):
    """Озвучка сцены диктором и героями (строки «Имя: реплика»). Запоминает, когда говорит каждый герой."""
    mp3 = Path(folder) / "audio" / f"{sc['id']}.mp3"
    mp3.parent.mkdir(parents=True, exist_ok=True)
    key = f"{voice}|{tune}|c3{int(bool(polish))}|{sc['narration']}|" + "|".join(f"{h.get('name')}:{h.get('voice')}:{h.get('pitch_off', 0)}" for h in (cast or []))
    if sc.get("audio_dirty") or not mp3.exists() or sc.get("voice_key") != key or "talkwin" not in sc:
        lines = parse_lines(sc["narration"], cast)
        parts, pos, wins = [], 0.0, {}
        try:
            for i, (h, t) in enumerate(lines):
                v = (h.get("voice") or voice) if h else voice
                sp = mp3.with_name(f"{mp3.stem}_seg{i}.mp3")
                tn = tune
                if h and (h.get("pitch_off") or h.get("rate_off")):
                    md_, r_, p_ = parse_tune(tune)
                    tn = tune_str({"mood": md_, "rate": r_ + int(h.get("rate_off") or 0), "pitch": p_ + int(h.get("pitch_off") or 0)})
                make_voice(t, v, sp, okey, log, tn)
                parts.append(sp)
                dd = audio_duration(sp) + 0.06
                if h:
                    wins.setdefault(h["name"].strip().lower(), []).append([round(pos, 3), round(pos + dd - 0.06, 3)])
                pos += dd
            ins = [x for sp in parts for x in ("-i", sp)]
            flt = ";".join(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,apad=pad_dur=0.06[a{i}]" for i in range(len(parts)))
            flt += ";" + "".join(f"[a{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1[a]"
            run(["ffmpeg", "-y", *ins, "-filter_complex", flt, "-map", "[a]", "-c:a", "libmp3lame", "-b:a", "192k", mp3])
        finally:
            for sp in parts:
                sp.unlink(missing_ok=True)
        level_voice(mp3, polish)
        trim_tail_silence(mp3)
        sc["talkwin"] = wins
        sc["audio_dirty"] = False
        sc["voice_key"] = key
    return mp3


def cartoon_voices_all(folder, proj, voice, okey, log, cast):
    scenes = proj["scenes"]
    done = [0]

    def one(sc):
        m = cartoon_voice(sc, folder, sc.get("voice") or voice, okey, log, info_scene_tune(sc, proj), proj.get("polish", True), cast)
        done[0] += 1
        log(f"Озвучено {done[0]} из {len(scenes)}")
        return m
    with ThreadPoolExecutor(3) as ex:
        return list(ex.map(one, scenes))


def with_outfit(spec, scene):
    """Ручной выбор для сцены (одежда, поза, место, первое лицо) сильнее решения Claude."""
    sc_ = scene or {}
    if isinstance(spec, dict) and (sc_.get("cam2d") or sc_.get("crowd") or sc_.get("world")):
        spec = dict(spec)
        if sc_.get("cam2d"):
            spec["cam"] = sc_["cam2d"]
        if sc_.get("world") in ("2d", "3d"):
            spec["world"] = sc_["world"]
        if sc_.get("crowd"):
            els = [e for e in (spec.get("elements") or []) if isinstance(e, dict) and e.get("type") != "crowd"]
            spec["elements"] = els + [{"type": "crowd", "kinds": sc_["crowd"], "n": 12, "anim": sc_.get("crowd_anim") or "walk",
                                       "dir": "both" if (sc_.get("crowd_anim") or "walk") == "walk" else "right", "spread": 1.0, "layer": "back", "pos": [0.5, 0.8]}]
    if isinstance(spec, dict) and (sc_.get("outfit") or sc_.get("pose") or sc_.get("seat") or sc_.get("pov")):
        spec = dict(spec)
        if sc_.get("outfit"):
            spec["outfit_force"] = sc_["outfit"]
        if sc_.get("pose"):
            spec["pose_force"] = sc_["pose"]
        if sc_.get("seat"):
            spec["seat_force"] = sc_["seat"]
        if sc_.get("pov"):
            spec["pov"] = sc_["pov"]
    return spec


# ---------------------------------------------------------------- v4: мир 2D/3D, библиотека стилей, авто-режиссёр
def apply_world(proj):
    """Мир проекта (2D/3D) и выбранный из библиотеки стиль -> настройки движка."""
    if anim2d is None or not hasattr(anim2d, "_WORLD"):
        return
    p = proj or {}
    w = anim2d._WORLD
    w["mode"] = p.get("world") if p.get("world") in ("2d", "3d") else "2d"
    w["look"] = p.get("lib_look") or ""
    w["grade"] = p.get("lib_grade") or ""
    w["cam"] = p.get("lib_cam") or ""
    w["scroll"] = float(p.get("lib_scroll") or 0)


STYLE_LIB_FILE = OUT_ROOT / "style_library.json"


def lib_load():
    try:
        d = json.loads(STYLE_LIB_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def lib_save(items):
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    STYLE_LIB_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def style_from_video(akey, src, folder, log):
    """Вставили видео (файл/ссылка) -> Claude разбирает рисовку и возвращает готовый стиль для 2D/3D движка."""
    jpgs, transcript = reference_frames(src, Path(folder) / "libref", log, n=10)
    log("Claude разбирает рисовку и анимацию…")
    styles = sorted(anim2d.STYLE_FUNCS.keys())
    looks = sorted(anim2d.LOOK_FUNCS.keys()) if hasattr(anim2d, "LOOK_FUNCS") else []
    grades = [g for g in (anim2d.GRADES if isinstance(anim2d.GRADES, list) else list(anim2d.GRADES)) if g]
    sysmsg = ("You analyse frames of a reference video and map its look onto OUR procedural cartoon engine. Return ONLY valid JSON: "
              '{"name": short title in Russian, "charstyle": one of ' + json.dumps(styles) + ', "look": one of ' + json.dumps(looks) + ' or "", "grade": one of ' + json.dumps(grades) +
              ' or "", "cam": one of ["follow","chase","lead","treadmill","orbit3d","push","drift","handheld","dolly","orbit",""], "world": "2d" or "3d" (3d if the reference looks 3D-rendered), '
              '"scroll": number 0-1 (0.3 if the background scrolls past a walking/running hero, else 0), "art_prompt": English 40-80 words reproducing the look for an image model, '
              '"notes": English 80-160 words of direction notes: pacing, camera habits, crowds, props, colour mood, using plain words}. '
              "No double quotes inside values.")
    data = parse_json_text(claude_vision(akey, sysmsg, "Frames in order." + (("\nTranscript:\n" + transcript[:1500]) if transcript else ""), jpgs, 1800, "стиль из видео"))
    ok = lambda v, lst: v if v in lst else ""
    return {"name": str(data.get("name") or "Стиль")[:50], "charstyle": ok(data.get("charstyle"), styles), "look": ok(data.get("look"), looks),
            "grade": ok(data.get("grade"), grades), "cam": ok(data.get("cam"), list(anim2d.CAMS)),
            "world": "3d" if data.get("world") == "3d" else "2d", "scroll": max(0.0, min(1.0, float(data.get("scroll") or 0))),
            "art_prompt": str(data.get("art_prompt") or "")[:700], "notes": str(data.get("notes") or "")[:1200], "created": time.strftime("%Y-%m-%d %H:%M")}


def style_apply(proj, st):
    proj["charstyle"] = st.get("charstyle") or ""
    proj["world"] = st.get("world") or "2d"
    proj["lib_look"], proj["lib_grade"], proj["lib_cam"] = st.get("look") or "", st.get("grade") or "", st.get("cam") or ""
    proj["lib_scroll"] = st.get("scroll") or 0
    proj["ref2d"] = ("Style notes: " + (st.get("notes") or "") + (" Art look: " + st["art_prompt"] if st.get("art_prompt") else ""))[:2500]
    proj["lib_name"] = st.get("name") or ""


def director_plan(akey, scenes, heroes, lang_name, log):
    """Авто-режиссёр: Claude для каждой сцены выбирает тон/скорость/высоту голоса, свет, камеру, массовку, одежду; и тембр каждому герою."""
    moods = sorted({v for v in MOODS.values() if v})
    outfits = sorted(v for v in SCENE_OUTFITS.values() if v)
    grades = [k for k in INFO_GRADES if k]
    amb = [k for k in INFO_AMBIENCE if k]
    cams2d = [c for c in anim2d.CAMS]
    lines = [f"{i + 1}. {str(s.get('narration') or '')[:300]}" for i, s in enumerate(scenes)]
    names = [h.get("name") for h in heroes]
    sysmsg = ("You are a film director and sound director for a narrated cartoon video. For EVERY scene decide how it should sound and look so the whole video feels powerful and cinematic, "
              "with rising and falling intensity (not the same everywhere). Return ONLY valid JSON: "
              '{"scenes": [{"mood": one of ' + json.dumps(moods) + ' or "", "rate_off": int -25..25 (speech speed, negative=slower), "pitch_off": int -30..30, '
              '"grade": one of ' + json.dumps(grades) + ' or "", "ambience": one of ' + json.dumps(amb) + ' or "", "cam2d": one of ' + json.dumps(cams2d) + ' (use follow/chase when someone moves or runs, orbit3d for 3D worlds), '
              '"crowd": "" or one of people|panic|zombies|city|animals|runners (background crowd when the place is busy, a horde, a chase), "crowd_anim": "walk" or "run", '
              '"outfit": "" or one of ' + json.dumps(outfits) + ' (only when clothes should change for the situation)}], '
              '"heroes": {hero name: {"pitch_off": int -30..30, "rate_off": int -20..20}}}. '
              f"Scenes in {lang_name}. Hero names: {names}. Make the climax louder/faster and the quiet moments slower; vary cameras; the number of scene objects must equal the number of scenes.")
    data = parse_json_text(claude_text(akey, sysmsg, "\n".join(lines), 6000, "авто-режиссёр"))
    out = data.get("scenes") if isinstance(data, dict) else None
    if not isinstance(out, list):
        raise RuntimeError("Claude вернул план не в том виде, нажмите ещё раз")
    return out, (data.get("heroes") if isinstance(data.get("heroes"), dict) else {})


def director_apply(proj, scenes, plan, hero_tones):
    moods = {v for v in MOODS.values() if v}
    outfits = {v for v in SCENE_OUTFITS.values() if v}
    n = 0
    for s, d in zip(scenes, plan):
        if not isinstance(d, dict):
            continue
        if d.get("mood") in moods:
            s["mood"] = d["mood"]
        for k, lo, hi in (("rate_off", -25, 25), ("pitch_off", -30, 30)):
            try:
                s[k] = max(lo, min(hi, int(d.get(k) or 0)))
            except (TypeError, ValueError):
                pass
        if d.get("grade") in INFO_GRADES:
            s["grade"] = d["grade"]
        if d.get("ambience") in INFO_AMBIENCE:
            s["ambience"] = d["ambience"]
        if d.get("cam2d") in anim2d.CAMS:
            s["cam2d"] = d["cam2d"]
        s["crowd"] = d.get("crowd") if d.get("crowd") in ("people", "panic", "zombies", "city", "animals", "runners") else ""
        s["crowd_anim"] = "run" if d.get("crowd_anim") == "run" else "walk"
        if d.get("outfit") in outfits and not s.get("outfit"):
            s["outfit"] = d["outfit"]
        n += 1
    for h in (proj.get("cast") or []):
        t = hero_tones.get(h.get("name")) if isinstance(hero_tones, dict) else None
        if isinstance(t, dict):
            try:
                h["pitch_off"] = max(-30, min(30, int(t.get("pitch_off") or 0)))
                h["rate_off"] = max(-20, min(20, int(t.get("rate_off") or 0)))
            except (TypeError, ValueError):
                pass
    return n


def info_plan_2d(proj, cast, akey, log):
    """Claude планирует 2D-кадры для сцен без плана. Возвращает список спецификаций (с нарезкой)."""
    scenes = proj["scenes"]
    heroes = [c for c in cast if c.get("enabled", True)]
    texts = [plain_text(s["narration"], cast) or s["narration"] for s in scenes]
    aibg = bool(proj.get("aibg"))
    need = [i for i, s in enumerate(scenes) if not s.get("spec2d_raw") or (aibg and not anim2d.has_bgprompt(s.get("spec2d_raw")))]
    anim2d._AIBG["on"] = aibg
    anim2d._REF["text"] = proj.get("ref2d") or ""
    anim2d._CHARSTYLE["default"] = proj.get("charstyle") or ""
    apply_world(proj)
    if need and akey:
        lang = LANGS.get(proj.get("lang"), LANGS["Английский (США)"])[0]
        got = anim2d.plan_specs(lambda sy, us: claude_text(akey, sy, us, 12000, "2D-анимация"),
                                [texts[i] for i in need], heroes, lang, proj.get("topic") or proj.get("title") or "", log=log)
        for i, sp in zip(need, got):
            if sp:
                scenes[i]["spec2d_raw"] = sp
    elif need and log:
        log("Нет ключа Claude: простая 2D-анимация")
    vertical = INFO_SIZES.get(proj.get("size"), (720, 1280))[1] >= INFO_SIZES.get(proj.get("size"), (720, 1280))[0]
    out = []
    for i, s in enumerate(scenes):
        sp = anim2d.norm_spec(with_outfit(s.get("spec2d_raw") or anim2d.auto_spec(texts[i], heroes, i), s), heroes, texts[i], i, vertical)
        out.append(sp)
    return out


class _CartoonBG:
    """Подменяет «фон» InfoScene: на каждом кадре отдаёт готовый кадр 2D-мультфильма."""

    def __init__(self, cs, W, H):
        self.cs, self.W, self.H, self.t = cs, W, H, 0.0

    def copy(self):
        im = self.cs.frame(self.t)
        if im.size != (self.W, self.H):
            im = im.resize((self.W, self.H), Image.BILINEAR)
        return im


class CartoonInfoScene(InfoScene):
    """Субтитры, звуковые эффекты, вспышки и ярлыки остаются как в инфо-видео, а картинку рисует 2D-мультфильм."""

    def __init__(self, sc, dur, W, H, cs, cast, **kw):
        sc2 = dict(sc)
        sc2["visual"] = {"type": "text", "title": ""}
        sc2["narration"] = plain_text(sc.get("narration", ""), cast) or sc.get("narration", "")
        sc2["cam"], sc2["grade"] = "none", sc.get("grade", "")
        try:                                              # имена героев в субтитрах красным, как в роликах-образцах
            hl_ = list(sc.get("hl") or [])
            have = {str(x).lstrip("!").lower() for x in hl_}
            for h_ in (cast or []):
                nm_ = str(h_.get("name", "")).strip()
                if nm_ and nm_.lower() not in have and re.search(r"\b" + re.escape(nm_) + r"\b", sc2["narration"], re.I):
                    hl_.append("!" + nm_.lower())
            sc2["hl"] = hl_
        except Exception:
            pass
        try:
            cs = anim2d.claim_names(cs)
        except Exception:
            pass
        self._cbg = _CartoonBG(cs, W, H)
        super().__init__(sc2, dur, W, H, bg=self._cbg, **kw)
        self.sprites, self.hud, self.cam = [], None, "static"

    def frame(self, t):
        self._cbg.t = t
        return super().frame(t)


SC = 1.0          # масштаб интерфейса (по DPI экрана)


def px(v):
    return max(1, int(round(v * SC)))


class FN:         # шрифты создаются, когда появился корневой Tk
    base = small = small_b = bold = h1 = h2 = h3 = tiny = mono = brand = rail = page = None


def init_fonts(root):
    fams = set(tkfont.families(root))
    fam = next((f for f in ("Segoe UI Variable Text", "Segoe UI", "Inter", "SF Pro Text",
                            "Helvetica Neue", "Ubuntu", "DejaVu Sans") if f in fams),
               tkfont.nametofont("TkDefaultFont").actual("family"))
    serif = next((f for f in ("Georgia", "Cambria", "Palatino Linotype", "Times New Roman",
                              "DejaVu Serif") if f in fams), fam)
    mono = next((f for f in ("Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono")
                 if f in fams), "Courier")

    def mk(size, weight="normal", family=fam):
        k = 96 / 72 if sys.platform == "darwin" else 1      # на Mac пункты мельче, чем в Windows
        return tkfont.Font(root=root, family=family, size=round(size * k), weight=weight)
    FN.base, FN.small, FN.tiny = mk(10), mk(9), mk(8)
    FN.small_b, FN.bold = mk(9, "bold"), mk(10, "bold")
    FN.h1, FN.h2, FN.h3 = mk(22, "bold"), mk(13, "bold"), mk(12, "bold")
    FN.mono = mk(9, family=mono)
    FN.brand = mk(14, "bold")
    FN.rail = mk(7, "bold")
    FN.page = mk(13, "bold")


_IMG = {}


def brand_image(name, height):
    """PNG бренда (рядом с app.py или в папке assets), масштабируется по высоте."""
    key = (name, height)
    if key not in _IMG:
        img = None
        for d in (HERE, HERE / "assets"):
            p = d / name
            if p.exists():
                try:
                    im = Image.open(p).convert("RGBA")
                    w = max(1, round(im.width * height / im.height))
                    img = ImageTk.PhotoImage(im.resize((w, height), Image.Resampling.LANCZOS))
                except Exception:
                    img = None
                break
        _IMG[key] = img
    return _IMG[key]


def rrect(cv, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def lbl(parent, text="", font=None, fg=TEXT, **kw):
    return tk.Label(parent, text=text, font=font or FN.base, fg=fg,
                    bg=parent.cget("bg"), bd=0, **kw)


def card(parent, bg=CARD):
    return tk.Frame(parent, bg=bg, highlightthickness=1,
                    highlightbackground=BORDER, highlightcolor=BORDER)


def make_entry(parent, show=""):
    return tk.Entry(parent, show=show, bg=FIELD, fg=TEXT, insertbackground=ACCENT,
                    relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER,
                    highlightcolor=ACCENT, selectbackground=ACCENT, selectforeground=ON_ACCENT,
                    font=FN.base)


def make_text(parent, height):
    return tk.Text(parent, height=height, wrap="word", bg=FIELD, fg=TEXT,
                   insertbackground=ACCENT, relief="flat", bd=0, padx=px(12), pady=px(10),
                   highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                   selectbackground=ACCENT, selectforeground=ON_ACCENT, font=FN.base,
                   undo=True, spacing3=px(2))


# ================================================================ анимации (7.1)
def _hx(c):
    if isinstance(c, str) and len(c) == 7 and c[0] == "#":
        try:
            return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
        except ValueError:
            return None
    return None


def mix(a, b, t):
    """Цвет между a и b (t от 0 до 1)."""
    if t <= 0:
        return a
    if t >= 1 or a == b:
        return b
    pa, pb = _hx(a), _hx(b)
    if not pa or not pb:
        return b if t >= 0.5 else a
    return "#%02x%02x%02x" % tuple(int(round(x + (y - x) * t)) for x, y in zip(pa, pb))


def ease_out(t):
    return 1 - (1 - t) ** 3


def ease_io(t):
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


class Motion:
    """Один общий таймер на все анимации (~60 кадров в секунду). Выключить: "animations": false в настройках."""
    ON = True
    jobs = {}
    _ticking = False

    @classmethod
    def run(cls, key, ms, fn, done=None, ease=ease_out):
        root = getattr(tk, "_default_root", None)
        if not cls.ON or ms <= 0 or root is None:
            cls.jobs.pop(key, None)
            try:
                fn(1.0)
                if done:
                    done()
            except Exception:
                pass
            return
        cls.jobs[key] = [None, ms / 1000.0, fn, done, ease]
        if not cls._ticking:
            cls._ticking = True
            try:
                root.after(1, cls._tick)
            except Exception:
                cls._ticking = False

    @classmethod
    def cancel(cls, key):
        cls.jobs.pop(key, None)

    @classmethod
    def busy(cls, key):
        return key in cls.jobs

    @classmethod
    def _tick(cls):
        now = time.perf_counter()
        for key, j in list(cls.jobs.items()):
            if j[0] is None:
                j[0] = now
            t0, dur, fn, done, ease = j
            t = min(1.0, (now - t0) / dur)
            try:
                fn(ease(t))
            except Exception:
                if cls.jobs.get(key) is j:
                    cls.jobs.pop(key, None)
                continue
            if t >= 1.0:
                if cls.jobs.get(key) is j:
                    cls.jobs.pop(key, None)
                if done:
                    try:
                        done()
                    except Exception:
                        pass
        root = getattr(tk, "_default_root", None)
        if cls.jobs and root is not None:
            try:
                root.after(15, cls._tick)
                return
            except Exception:
                cls.jobs.clear()
        cls._ticking = False


def smooth_scroll(cv, d):
    """Плавная прокрутка колёсиком вместо рывков."""
    try:
        top, bot = cv.yview()
    except tk.TclError:
        return
    vis = bot - top
    if vis >= 0.999:
        return
    key = ("scr", str(cv))
    tgt = getattr(cv, "_sm_tgt", None)
    if tgt is None or not Motion.busy(key):
        tgt = top
    step = max(px(90), cv.winfo_height() * 0.2) / max(cv.winfo_height() / max(vis, 1e-6), 1.0)
    tgt = max(0.0, min(1.0 - vis, tgt + d * step))
    cv._sm_tgt = tgt
    start = top
    Motion.run(key, 240, lambda k: cv.yview_moveto(start + (tgt - start) * k))


class Tip:
    """Всплывающая подсказка у кнопки."""

    def __init__(self, widget, text, side="bottom"):
        self.w, self.text, self.tw, self.job, self.side = widget, text, None, None, side
        widget.bind("<Enter>", self._enter, add="+")
        widget.bind("<Leave>", self._leave, add="+")
        widget.bind("<ButtonPress>", self._leave, add="+")

    def _enter(self, _e=None):
        self._leave()
        self.job = self.w.after(450, self._show)

    def _show(self):
        self.job = None
        self.tw = tw = tk.Toplevel(self.w)
        tw.overrideredirect(True)
        try:
            tw.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        tk.Label(tw, text=self.text, bg="#26262C", fg=TEXT, font=FN.small, padx=px(10),
                 pady=px(5), bd=0, highlightthickness=1,
                 highlightbackground=BORDER).pack()
        tw.update_idletasks()
        if self.side == "right":
            x = self.w.winfo_rootx() + self.w.winfo_width() + px(8)
            y = self.w.winfo_rooty() + (self.w.winfo_height() - tw.winfo_reqheight()) // 2
        else:
            x, y = self.w.winfo_rootx(), self.w.winfo_rooty() + self.w.winfo_height() + px(6)
        tw.geometry(f"+{x}+{y}")
        Motion.run(("tip", id(self)), 170, lambda k: tw.attributes("-alpha", k))

    def _leave(self, _e=None):
        if self.job is not None:
            self.w.after_cancel(self.job)
            self.job = None
        if self.tw is not None:
            self.tw.destroy()
            self.tw = None


class RBtn(tk.Canvas):
    """Скруглённая кнопка: наведение, нажатие, отключение, иконки."""
    STYLES = {
        "primary": dict(bg=ACCENT, hover=ACCENT_H, press=ACCENT_D, fg=ON_ACCENT, border="",
                        dis="#3A3118", dis_fg="#8C7A4A"),
        "secondary": dict(bg=FIELD, hover="#2C2C33", press="#141417", fg=TEXT, border=BORDER,
                          dis=FIELD, dis_fg=DIM),
        "danger": dict(bg="#2A1517", hover="#3A1B1E", press="#1E1012", fg=BAD, border="#4B2327",
                       dis="#2A1517", dis_fg=DIM),
        "ghost": dict(bg=None, hover="#232328", press="#1B1B20", fg=MUTED, border="",
                      dis=None, dis_fg=DIM),
        "chip": dict(bg=FIELD, hover="#2C2C33", press="#141417", fg=MUTED, border=BORDER,
                     dis=FIELD, dis_fg=DIM),
        "seg_on": dict(bg=ACCENT_BG, hover="#3A3016", press=ACCENT_BG, fg=GOLD_TXT,
                       border=ACCENT, dis=ACCENT_BG, dis_fg=DIM),
        "seg_off": dict(bg=FIELD, hover="#2C2C33", press="#141417", fg=MUTED, border=BORDER,
                        dis=FIELD, dis_fg=DIM),
        "tab_on": dict(bg=ACCENT_BG, hover="#3A3016", press=ACCENT_BG, fg="#FFE7A8",
                       border=ACCENT, dis=ACCENT_BG, dis_fg=DIM),
        "tab_off": dict(bg=None, hover="#1B1B20", press="#141417", fg=MUTED, border="",
                        dis=None, dis_fg=DIM),
        "rail_on": dict(bg="#1E1E22", hover="#1E1E22", press="#1E1E22", fg=ACCENT, border="",
                        dis=None, dis_fg=DIM),
        "rail_off": dict(bg=None, hover="#18181B", press="#18181B", fg=MUTED, border="",
                         dis=None, dis_fg=DIM),
    }

    def __init__(self, master, text, command=None, variant="secondary", height=36,
                 width=None, pad=18, font=None, icon=None):
        self._bgp = master.cget("bg")
        super().__init__(master, bg=self._bgp, highlightthickness=0, bd=0, cursor="hand2")
        self._text, self._command, self._variant, self._icon = text, command, variant, icon
        self._state, self._hover, self._down = "normal", False, False
        self._font = font or FN.bold
        self._bh, self._pad = px(height), px(pad)
        self._fixed = px(width) if width else None
        self._layout()
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, down=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(down=True))
        self.bind("<ButtonRelease-1>", self._release)

    def _layout(self):
        self._bw = self._fixed or (self._font.measure(self._text) + 2 * self._pad)
        tk.Canvas.configure(self, width=self._bw, height=self._bh)
        self._draw()

    def _set(self, hover=None, down=None):
        if hover is not None:
            self._hover = hover
        if down is not None:
            self._down = down
        self._draw()

    def _release(self, e):
        was = self._down
        self._down = False
        self._draw()
        if (was and self._state != "disabled" and self._command
                and 0 <= e.x <= self._bw and 0 <= e.y <= self._bh):
            self._command()

    def _target(self):
        st = self.STYLES[self._variant]
        base = st["bg"] or self._bgp
        bd = st["border"] or ""
        if self._state == "disabled":
            return (st["dis"] or self._bgp), st["dis_fg"], bd
        fill = st["press"] if self._down else st["hover"] if self._hover else base
        if self._hover and bd and self._variant in ("secondary", "chip", "seg_off"):
            bd = "#4A4A52"
        return fill, st["fg"], bd

    def _draw(self):
        tgt = self._target()
        cur = getattr(self, "_cur", None)
        key = ("btn", id(self))
        if cur is None or cur == tgt or len(cur) != len(tgt) or not Motion.ON:
            Motion.cancel(key)
            self._paint(tgt)
            return
        c0 = cur
        Motion.run(key, 120 if (self._hover or self._down) else 220,
                   lambda k: self._paint(tuple(mix(a, b, k) for a, b in zip(c0, tgt))))

    def _paint(self, cols):
        self._cur = cols
        fill, fg, bd = cols
        self.delete("all")
        r = min(px(10), self._bh // 2)
        rrect(self, 1, 1, self._bw - 1, self._bh - 1, r, fill=fill, outline=bd)
        if self._icon:
            self._draw_icon(fg, fill)
        else:
            self.create_text(self._bw // 2, self._bh // 2, text=self._text, fill=fg,
                             font=self._font)

    def _draw_icon(self, fg, fill):
        cx, cy = self._bw / 2, self._bh / 2
        lw, lw1 = max(2, px(2)), max(1, px(1.5))
        s, ic = px(6), self._icon
        if ic in ("up", "down"):
            k = -1 if ic == "up" else 1
            self.create_line(cx - s, cy - k * s / 2, cx, cy + k * s / 2, cx + s, cy - k * s / 2,
                             fill=fg, width=lw, capstyle="round", joinstyle="round")
        elif ic == "copy":
            a, b, o = px(5), px(6), px(2)
            self.create_rectangle(cx - a + o, cy - b - o, cx + a + o, cy + b - o,
                                  outline=fg, width=lw1)
            self.create_rectangle(cx - a - o, cy - b + o, cx + a - o, cy + b + o,
                                  outline=fg, fill=fill, width=lw1)
        elif ic == "trash":
            a, b = px(5), px(6)
            self.create_line(cx - a - 1, cy - b + px(2), cx + a + 1, cy - b + px(2),
                             fill=fg, width=lw, capstyle="round")
            self.create_line(cx - px(2), cy - b + px(2), cx - px(2), cy - b,
                             cx + px(2), cy - b, cx + px(2), cy - b + px(2),
                             fill=fg, width=lw1)
            self.create_polygon(cx - a, cy - b + px(4), cx + a, cy - b + px(4),
                                cx + a - px(2), cy + b, cx - a + px(2), cy + b,
                                outline=fg, fill="", width=lw1)
        elif ic == "plus":
            self.create_line(cx - s, cy, cx + s, cy, fill=fg, width=lw, capstyle="round")
            self.create_line(cx, cy - s, cx, cy + s, fill=fg, width=lw, capstyle="round")
        elif ic == "play":
            self.create_polygon(cx - s * 0.6, cy - s, cx - s * 0.6, cy + s, cx + s, cy,
                                fill=fg, outline=fg, joinstyle="round")
        elif ic == "pause":
            for dx in (-s * 0.55, s * 0.55):
                self.create_rectangle(cx + dx - s * 0.32, cy - s, cx + dx + s * 0.32, cy + s,
                                      fill=fg, outline=fg)
        elif ic in ("prev", "next"):
            k = 1 if ic == "prev" else -1           # prev: |◀   next: ▶|
            self.create_polygon(cx - k * s * 0.9, cy, cx + k * s * 0.5, cy - s * 0.9,
                                cx + k * s * 0.5, cy + s * 0.9, fill=fg, outline=fg)
            self.create_line(cx - k * s * 1.0, cy - s * 0.9, cx - k * s * 1.0, cy + s * 0.9,
                             fill=fg, width=lw)
        elif ic in ("undo", "redo"):
            k = 1 if ic == "undo" else -1
            pts = [cx - k * s * 0.8, cy - s * 0.1, cx - k * s * 0.1, cy - s * 0.75,
                   cx + k * s * 0.75, cy - s * 0.2, cx + k * s * 0.6, cy + s * 0.7]
            self.create_line(*pts, smooth=True, fill=fg, width=lw, capstyle="round")
            self.create_polygon(cx - k * s * 1.1, cy + s * 0.05, cx - k * s * 0.45, cy - s * 0.55,
                                cx - k * s * 0.35, cy + s * 0.3, fill=fg, outline=fg)

    def configure(self, cnf=None, **kw):
        redraw = relayout = False
        if "state" in kw:
            self._state = kw.pop("state")
            redraw = True
        if "variant" in kw:
            self._variant = kw.pop("variant")
            redraw = True
        if "text" in kw:
            self._text = kw.pop("text")
            relayout = True
        if "command" in kw:
            self._command = kw.pop("command")
        if cnf or kw:
            tk.Canvas.configure(self, cnf, **kw)
        if relayout:
            self._layout()
        elif redraw:
            self._draw()
    config = configure


class RailBtn(RBtn):
    """Кнопка узкой панели слева: иконка + короткая подпись. Золотая полоска выбранной страницы
    одна на всю панель и плавно переезжает (App._rail_move)."""
    W, H = 64, 50

    def __init__(self, master, text, command=None, key="", tip=None):
        self._key, self._popk = key, 1.0
        super().__init__(master, text, command, variant="rail_off", height=self.H, width=self.W,
                         pad=2, font=FN.rail)
        if tip:
            Tip(self, tip, side="right")

    def _target(self):
        if self._variant == "rail_on":
            return "#1E1E22", ACCENT, "#F5D77E"
        if self._down:
            return "#1A1A1E", "#C9C9D0", "#C9C9D0"
        if self._hover:
            return "#19191C", "#E6E6EA", "#E6E6EA"
        return self._bgp, "#8E8E97", "#8E8E97"

    def _paint(self, cols):
        self._cur = cols
        fill, fg, lab = cols
        self.delete("all")
        w, h = self._bw, self._bh
        if fill != self._bgp:
            rrect(self, px(3), 1, w - px(3), h - 1, px(10), fill=fill, outline="")
        rail_icon(self, self._key, w / 2, px(17), px(9) * self._popk, fg, fill)
        self.create_text(w / 2, h - px(10), text=self._text, fill=lab, font=self._font)

    def configure(self, cnf=None, **kw):
        was = self._variant
        RBtn.configure(self, cnf, **kw)
        if self._variant == "rail_on" and was != "rail_on" and Motion.ON:
            Motion.run(("pop", id(self)), 380, self._pop_step, ease=lambda t: t)
    config = configure

    def _pop_step(self, k):
        self._popk = 1.0 + 0.2 * math.sin(math.pi * k) * (1 - 0.3 * k)
        if getattr(self, "_cur", None):
            self._paint(self._cur)

def rail_icon(c, key, cx, cy, s, fg, bg):
    """Векторные иконки панели (рисуются линиями, без шрифтов-символов)."""
    lw = max(2, px(1.8))
    L = dict(fill=fg, width=lw, capstyle="round", joinstyle="round")
    O = dict(outline=fg, width=lw)

    def box(x0, y0, x1, y1, r=3, **kw):
        rrect(c, cx + x0 * s, cy + y0 * s, cx + x1 * s, cy + y1 * s, px(r), fill=kw.get("fill", ""), outline=fg)

    if key == "premium":            # корона
        c.create_line(cx - s, cy + 0.7 * s, cx - s, cy - 0.5 * s, cx - 0.45 * s, cy + 0.05 * s, cx, cy - 0.85 * s,
                      cx + 0.45 * s, cy + 0.05 * s, cx + s, cy - 0.5 * s, cx + s, cy + 0.7 * s, cx - s, cy + 0.7 * s, **L)
    elif key == "animals":          # лапа
        c.create_oval(cx - 0.55 * s, cy - 0.05 * s, cx + 0.55 * s, cy + 0.85 * s, fill=fg, outline=fg)
        for dx, dy in ((-0.85, -0.25), (-0.32, -0.8), (0.32, -0.8), (0.85, -0.25)):
            c.create_oval(cx + (dx - 0.22) * s, cy + (dy - 0.24) * s, cx + (dx + 0.22) * s, cy + (dy + 0.24) * s,
                          fill=fg, outline=fg)
    elif key == "toon":             # хлопушка
        rrect(c, cx - s, cy - 0.25 * s, cx + s, cy + 0.85 * s, max(2, int(s * 0.25)), fill="", outline=fg, width=lw)
        c.create_line(cx - s, cy - 0.75 * s, cx + s, cy - 0.45 * s, **L)
        c.create_line(cx - 0.45 * s, cy - 0.68 * s, cx - 0.2 * s, cy - 0.3 * s, **L)
        c.create_line(cx + 0.25 * s, cy - 0.57 * s, cx + 0.5 * s, cy - 0.3 * s, **L)
        c.create_oval(cx - 0.4 * s, cy + 0.1 * s, cx - 0.15 * s, cy + 0.35 * s, fill=fg, outline="")
        c.create_oval(cx + 0.15 * s, cy + 0.1 * s, cx + 0.4 * s, cy + 0.35 * s, fill=fg, outline="")
    elif key == "games3d":          # геймпад
        rrect(c, cx - s, cy - 0.5 * s, cx + s, cy + 0.55 * s, max(2, int(s * 0.45)), fill="", outline=fg, width=lw)
        c.create_line(cx - s * 0.62, cy, cx - s * 0.22, cy, **L)
        c.create_line(cx - s * 0.42, cy - s * 0.2, cx - s * 0.42, cy + s * 0.2, **L)
        c.create_oval(cx + s * 0.3, cy - s * 0.18, cx + s * 0.5, cy + s * 0.02, fill=fg, outline="")
        c.create_oval(cx + s * 0.5, cy + s * 0.02, cx + s * 0.7, cy + s * 0.22, fill=fg, outline="")
    elif key == "trend":            # график вверх со стрелкой
        pts = (cx - s, cy + 0.6 * s, cx - 0.3 * s, cy - 0.05 * s, cx + 0.1 * s, cy + 0.35 * s, cx + s, cy - 0.6 * s)
        c.create_line(*pts, **L)
        c.create_line(cx + 0.45 * s, cy - 0.6 * s, cx + s, cy - 0.6 * s, cx + s, cy - 0.05 * s, **L)
    elif key == "balls3d":          # три шарика
        for dx, dy, k in ((-0.5, 0.35, 0.5), (0.5, 0.35, 0.5), (0.0, -0.45, 0.5)):
            c.create_oval(cx + (dx - k) * s, cy + (dy - k) * s, cx + (dx + k) * s, cy + (dy + k) * s, **O)
    elif key == "studio_p":         # хлопушка
        c.create_rectangle(cx - s, cy - 0.2 * s, cx + s, cy + 0.85 * s, **O)
        c.create_polygon(cx - s, cy - 0.35 * s, cx + s, cy - 0.85 * s, cx + s, cy - 0.5 * s, cx - s, cy - 0.0 * s,
                         fill=fg, outline=fg)
    elif key in ("infop", "info"):  # «i» в круге (премиум — со звёздочкой-точкой)
        c.create_oval(cx - s, cy - s, cx + s, cy + s, **O)
        c.create_line(cx, cy - 0.05 * s, cx, cy + 0.5 * s, **L)
        c.create_oval(cx - 1.2 * lw / 2, cy - 0.5 * s - lw / 2, cx + 1.2 * lw / 2, cy - 0.5 * s + lw / 2, fill=fg, outline=fg)
        if key == "infop":
            c.create_oval(cx + 0.55 * s, cy - 1.05 * s, cx + 1.05 * s, cy - 0.55 * s, fill=ACCENT, outline=bg, width=max(1, px(1)))
    elif key == "create":           # плюс в квадрате
        box(-1, -1, 1, 1, 5)
        c.create_line(cx - 0.45 * s, cy, cx + 0.45 * s, cy, **L)
        c.create_line(cx, cy - 0.45 * s, cx, cy + 0.45 * s, **L)
    elif key == "character":        # человек
        c.create_oval(cx - 0.38 * s, cy - s, cx + 0.38 * s, cy - 0.24 * s, **O)
        c.create_arc(cx - 0.85 * s, cy + 0.05 * s, cx + 0.85 * s, cy + 1.6 * s, start=0, extent=180, style="arc", **O)
    elif key == "chars":            # двое
        for dx, k in ((-0.45, 1.0), (0.5, 0.85)):
            c.create_oval(cx + (dx - 0.34 * k) * s, cy - 1.0 * s, cx + (dx + 0.34 * k) * s, cy - 0.3 * s, **O)
            c.create_arc(cx + (dx - 0.62 * k) * s, cy - 0.05 * s, cx + (dx + 0.62 * k) * s, cy + 1.3 * s,
                         start=0, extent=180, style="arc", **O)
    elif key == "editor":           # плёнка
        c.create_rectangle(cx - s, cy - 0.75 * s, cx + s, cy + 0.75 * s, **O)
        c.create_line(cx - 0.45 * s, cy - 0.75 * s, cx - 0.45 * s, cy + 0.75 * s, **L)
        c.create_line(cx + 0.45 * s, cy - 0.75 * s, cx + 0.45 * s, cy + 0.75 * s, **L)
        c.create_line(cx - 0.45 * s, cy, cx + 0.45 * s, cy, **L)
    elif key == "studio":           # ползунки
        for i, (y, kx) in enumerate(((-0.6, -0.35), (0.0, 0.45), (0.6, -0.1))):
            c.create_line(cx - s, cy + y * s, cx + s, cy + y * s, **L)
            r = 0.22 * s
            c.create_oval(cx + kx * s - r, cy + y * s - r, cx + kx * s + r, cy + y * s + r, fill=bg, outline=fg, width=lw)
    elif key == "publish":          # отправка: ракета-стрелка из коробки
        c.create_line(cx - s, cy + 0.1 * s, cx - s, cy + 0.9 * s, cx + s, cy + 0.9 * s, cx + s, cy + 0.1 * s, **L)
        c.create_line(cx, cy + 0.35 * s, cx, cy - s, **L)
        c.create_line(cx - 0.5 * s, cy - 0.5 * s, cx, cy - s, cx + 0.5 * s, cy - 0.5 * s, **L)
    elif key == "upload":           # стрелка вверх в круге
        c.create_oval(cx - s, cy - s, cx + s, cy + s, **O)
        c.create_line(cx, cy + 0.5 * s, cx, cy - 0.5 * s, **L)
        c.create_line(cx - 0.4 * s, cy - 0.1 * s, cx, cy - 0.5 * s, cx + 0.4 * s, cy - 0.1 * s, **L)
    elif key == "shorts":           # вертикальный экран с play
        box(-0.6, -1, 0.6, 1, 4)
        c.create_polygon(cx - 0.18 * s, cy - 0.3 * s, cx - 0.18 * s, cy + 0.3 * s, cx + 0.3 * s, cy, fill=fg, outline=fg)
    elif key == "channel":          # экран-плеер
        box(-1, -0.72, 1, 0.72, 5)
        c.create_polygon(cx - 0.25 * s, cy - 0.32 * s, cx - 0.25 * s, cy + 0.32 * s, cx + 0.35 * s, cy, fill=fg, outline=fg)
    elif key == "schedule":         # календарь
        c.create_rectangle(cx - s, cy - 0.7 * s, cx + s, cy + 0.9 * s, **O)
        c.create_line(cx - s, cy - 0.2 * s, cx + s, cy - 0.2 * s, **L)
        c.create_line(cx - 0.45 * s, cy - s, cx - 0.45 * s, cy - 0.5 * s, **L)
        c.create_line(cx + 0.45 * s, cy - s, cx + 0.45 * s, cy - 0.5 * s, **L)
    elif key == "music":            # нота
        c.create_oval(cx - 0.95 * s, cy + 0.3 * s, cx - 0.25 * s, cy + 0.9 * s, fill=fg, outline=fg)
        c.create_line(cx - 0.3 * s, cy + 0.6 * s, cx - 0.3 * s, cy - 0.9 * s, cx + 0.8 * s, cy - 0.55 * s, cx + 0.8 * s, cy - 0.1 * s, **L)
    elif key == "aiw":              # облачко чата с искрой
        c.create_line(cx - s, cy - 0.55 * s, cx - s, cy + 0.35 * s, cx - 0.35 * s, cy + 0.35 * s, cx - 0.65 * s, cy + 0.95 * s,
                      cx + 0.1 * s, cy + 0.35 * s, cx + s, cy + 0.35 * s, cx + s, cy - 0.55 * s, cx - s, cy - 0.55 * s, **L)
        for dx, dy, r_ in ((-0.45, -0.1, 0.13), (0.0, -0.1, 0.13), (0.45, -0.1, 0.13)):
            c.create_oval(cx + (dx - r_) * s, cy + (dy - r_) * s, cx + (dx + r_) * s, cy + (dy + r_) * s, fill=fg, outline=fg)
        c.create_line(cx + 0.95 * s, cy - 1.25 * s, cx + 0.95 * s, cy - 0.75 * s, fill=ACCENT, width=lw, capstyle="round")
        c.create_line(cx + 0.7 * s, cy - 1.0 * s, cx + 1.2 * s, cy - 1.0 * s, fill=ACCENT, width=lw, capstyle="round")
    else:                           # ниша: сетка 2×2
        for dx in (-1, 0.15):
            for dy in (-1, 0.15):
                rrect(c, cx + dx * s, cy + dy * s, cx + (dx + 0.85) * s, cy + (dy + 0.85) * s, px(2), fill="", outline=fg)


class Toggle(tk.Canvas):
    def __init__(self, master, var):
        super().__init__(master, width=px(44), height=px(24), bg=master.cget("bg"),
                         highlightthickness=0, bd=0, cursor="hand2")
        self.var = var
        self._k = 1.0 if var.get() else 0.0
        self.bind("<Button-1>", lambda e: self.var.set(not self.var.get()))
        var.trace_add("write", lambda *a: self._anim())
        self._draw()

    def _anim(self):
        try:
            tgt = 1.0 if self.var.get() else 0.0
        except tk.TclError:
            return
        k0 = self._k
        Motion.run(("tg", id(self)), 190, lambda e: self._paint(k0 + (tgt - k0) * e))

    def _draw(self):
        self._paint(self._k)

    def _paint(self, k):
        self._k = k
        self.delete("all")
        w, h = px(44), px(24)
        rrect(self, 1, 1, w - 1, h - 1, h // 2, fill=mix("#3A3A41", ACCENT, k), outline="")
        r = h // 2 - px(4)
        cx = h // 2 + (w - h) * k
        self.create_oval(cx - r, h // 2 - r, cx + r, h // 2 + r,
                         fill=mix("#E8E8EC", ON_ACCENT, k), outline="")


class DarkCheck(tk.Frame):
    """Галочка в стиле программы вместо белой системной: плавно заливается золотом.
    Подменяет tk.Checkbutton во всех модулях (те же параметры: text, variable, command, bg, fg, font)."""

    def __init__(self, master=None, cnf=None, **kw):
        kw = dict(cnf or {}, **kw)
        bg = kw.pop("bg", None) or kw.pop("background", None) or master.cget("bg")
        kw.pop("background", None)
        fg = kw.pop("fg", None) or kw.pop("foreground", None) or TEXT
        kw.pop("foreground", None)
        self._var = kw.pop("variable", None)
        if self._var is None:
            self._var = tk.IntVar(master, value=0)
        self._on, self._off = kw.pop("onvalue", 1), kw.pop("offvalue", 0)
        self._cmd = kw.pop("command", None)
        text, font = kw.pop("text", ""), kw.pop("font", None) or FN.small
        wrap, justify = kw.pop("wraplength", 0), kw.pop("justify", "left")
        self._state = kw.pop("state", "normal")
        keep = {k: kw[k] for k in ("width", "height", "name") if k in kw}
        super().__init__(master, bg=bg, cursor="hand2", **keep)
        self._fg, self._hover = fg, False
        sz = px(16) + 2
        self._cv = tk.Canvas(self, width=sz, height=sz, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self._cv.pack(side="left", padx=(0, px(6)))
        self._lb = tk.Label(self, text=text, bg=bg, fg=fg, font=font, bd=0, wraplength=wrap,
                            justify=justify, cursor="hand2", anchor="w")
        self._lb.pack(side="left", fill="x")
        for w_ in (self, self._cv, self._lb):
            w_.bind("<Button-1>", lambda e: self.invoke(), add="+")
            w_.bind("<Enter>", lambda e: self._set_hover(True), add="+")
            w_.bind("<Leave>", lambda e: self.after(10, self._check_leave), add="+")
        self._k = 1.0 if self._is_on() else 0.0
        try:
            self._tr = self._var.trace_add("write", lambda *a: self._anim())
        except Exception:
            self._tr = None
        self.bind("<Destroy>", self._untrace, add="+")
        self._paint(self._k)

    def _untrace(self, e=None):
        if e is not None and e.widget is not self:
            return
        try:
            if self._tr:
                self._var.trace_remove("write", self._tr)
        except Exception:
            pass
        self._tr = None

    def _is_on(self):
        try:
            v = self._var.get()
        except (tk.TclError, ValueError):
            return False
        if isinstance(v, bool):
            return v == bool(self._on)
        return str(v) == str(self._on)

    def _set_hover(self, v):
        if v != self._hover:
            self._hover = v
            self._paint(self._k)

    def _check_leave(self):
        try:
            w = self.winfo_containing(*self.winfo_pointerxy())
        except (tk.TclError, KeyError):
            w = None
        if w not in (self, self._cv, self._lb):
            self._set_hover(False)

    def _anim(self):
        tgt = 1.0 if self._is_on() else 0.0
        k0 = self._k
        Motion.run(("chk", id(self)), 200, lambda e: self._paint(k0 + (tgt - k0) * e))

    def _paint(self, k):
        self._k = k
        c, s, o = self._cv, px(16), 1
        c.delete("all")
        dis = self._state == "disabled"
        edge = mix("#5A5A63" if (self._hover and not dis) else "#3E3E46", ACCENT, k)
        rrect(c, o, o, o + s, o + s, px(4), fill=mix(FIELD, ACCENT if not dis else ACCENT_D, k), outline=edge)
        if k > 0.03:
            p = [(0.25, 0.53), (0.43, 0.71), (0.77, 0.31)]
            l1 = math.hypot(p[1][0] - p[0][0], p[1][1] - p[0][1])
            l2 = math.hypot(p[2][0] - p[1][0], p[2][1] - p[1][1])
            run = (l1 + l2) * min(1.0, k * 1.15)
            pts = [p[0]]
            if run <= l1:
                f = run / l1
                pts.append((p[0][0] + (p[1][0] - p[0][0]) * f, p[0][1] + (p[1][1] - p[0][1]) * f))
            else:
                f = (run - l1) / l2
                pts += [p[1], (p[1][0] + (p[2][0] - p[1][0]) * f, p[1][1] + (p[2][1] - p[1][1]) * f)]
            xy = []
            for x_, y_ in pts:
                xy += [o + x_ * s, o + y_ * s]
            if len(xy) >= 4:
                c.create_line(*xy, fill=ON_ACCENT, width=max(2, px(2)), capstyle="round", joinstyle="round")
        self._lb.configure(fg=DIM if dis else self._fg)

    def invoke(self):
        if self._state == "disabled":
            return
        self._var.set(self._off if self._is_on() else self._on)
        if self._cmd:
            self._cmd()

    def toggle(self):
        self._var.set(self._off if self._is_on() else self._on)

    def select(self):
        self._var.set(self._on)

    def deselect(self):
        self._var.set(self._off)

    def configure(self, cnf=None, **kw):
        kw = dict(cnf or {}, **kw)
        if "state" in kw:
            self._state = str(kw.pop("state"))
            self._paint(self._k)
        if "text" in kw:
            self._lb.configure(text=kw.pop("text"))
        if "command" in kw:
            self._cmd = kw.pop("command")
        if "font" in kw:
            self._lb.configure(font=kw.pop("font"))
        if "wraplength" in kw:
            self._lb.configure(wraplength=kw.pop("wraplength"))
        for a in ("fg", "foreground"):
            if a in kw:
                self._fg = kw.pop(a)
                self._lb.configure(fg=self._fg)
        for a in ("bg", "background"):
            if a in kw:
                b = kw.pop(a)
                tk.Frame.configure(self, bg=b)
                self._cv.configure(bg=b)
                self._lb.configure(bg=b)
        if "variable" in kw:
            self._untrace()
            self._var = kw.pop("variable")
            self._tr = self._var.trace_add("write", lambda *a: self._anim())
            self._paint(1.0 if self._is_on() else 0.0)
        for a in ("width", "height"):
            if a in kw:
                tk.Frame.configure(self, **{a: kw.pop(a)})
        return None
    config = configure

    def cget(self, k):
        if k == "state":
            return self._state
        if k in ("text", "font", "wraplength"):
            return self._lb.cget(k)
        return tk.Frame.cget(self, k)
    __getitem__ = cget

    def __setitem__(self, k, v):
        self.configure(**{k: v})


tk.Checkbutton = DarkCheck


class Slider(tk.Canvas):
    def __init__(self, master, var, lo=0, hi=100, width=190):
        self._sw, self._sh = px(width), px(26)
        super().__init__(master, width=self._sw, height=self._sh, bg=master.cget("bg"),
                         highlightthickness=0, bd=0, cursor="hand2")
        self.var, self.lo, self.hi = var, lo, hi
        self.bind("<Button-1>", self._move)
        self.bind("<B1-Motion>", self._move)
        var.trace_add("write", lambda *a: self._draw())
        self._draw()

    def _move(self, e):
        pad = px(10)
        frac = min(max((e.x - pad) / max(self._sw - 2 * pad, 1), 0), 1)
        self.var.set(int(round(self.lo + frac * (self.hi - self.lo))))

    def _draw(self):
        self.delete("all")
        pad, y, t = px(10), self._sh // 2, px(2)
        try:
            v = self.var.get()
        except tk.TclError:
            v = 0
        xv = pad + (v - self.lo) / (self.hi - self.lo) * (self._sw - 2 * pad)
        rrect(self, pad, y - t, self._sw - pad, y + t, t, fill="#3A3A41", outline="")
        if xv - pad > px(5):
            rrect(self, pad, y - t, xv, y + t, t, fill=ACCENT, outline="")
        r = px(8)
        self.create_oval(xv - r, y - r, xv + r, y + r, fill="#F3EFE4", outline=ACCENT, width=2)


class Stepper(tk.Frame):
    def __init__(self, master, var, lo, hi, step=1, fmt=None, zero_label=None):
        super().__init__(master, bg=master.cget("bg"))
        self.var, self.lo, self.hi, self.step = var, lo, hi, step
        self.fmt, self.zero_label = fmt, zero_label
        RBtn(self, "−", lambda: self.bump(-1), height=34, width=34, pad=0,
             variant="secondary").pack(side="left")
        self.lab = lbl(self, "", FN.bold)
        self.lab.configure(width=7)
        self.lab.pack(side="left", padx=px(2))
        RBtn(self, "+", lambda: self.bump(1), height=34, width=34, pad=0,
             variant="secondary").pack(side="left")
        var.trace_add("write", lambda *a: self.refresh())
        self.refresh()

    def bump(self, d):
        try:
            v = self.var.get()
        except tk.TclError:
            v = 0
        v = min(max(v + d * self.step, self.lo), self.hi)
        self.var.set(round(v, 2) if isinstance(self.step, float) else int(v))

    def refresh(self):
        try:
            v = self.var.get()
        except tk.TclError:
            v = 0
        if self.zero_label and v == 0:
            self.lab.configure(text=self.zero_label)
        else:
            self.lab.configure(text=self.fmt(v) if self.fmt else str(v))


class Segmented(tk.Frame):
    def __init__(self, master, options, var, labels=None):
        super().__init__(master, bg=master.cget("bg"))
        self.var, self.btns = var, {}
        for o in options:
            b = RBtn(self, (labels or {}).get(o, o), lambda v=o: self.var.set(v),
                     variant="seg_off", height=34, pad=12, font=FN.small_b)
            b.pack(side="left", padx=(0, px(4)))
            self.btns[o] = b
        var.trace_add("write", lambda *a: self._sync())
        self._sync()

    def _sync(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        cur = self.var.get()
        for o, b in self.btns.items():
            b.configure(variant="seg_on" if o == cur else "seg_off")


class Flow(tk.Frame):
    """Контейнер, который переносит кнопки на новую строку по ширине окна."""
    def __init__(self, master, gapx=6, gapy=5, bg=None):
        super().__init__(master, bg=bg or master.cget("bg"), height=px(40))
        self.items, self.gx, self.gy, self._lw = [], px(gapx), px(gapy), 0
        self.bind("<Configure>", self._on_cfg)

    def add(self, w):
        self.items.append(w)
        self.relayout()

    def relayout(self, width=None):
        try:
            W = width or self.winfo_width()
            if W < 80:
                W = px(720)
            x = y = rowh = 0
            for w in self.items:
                ww, wh = w.winfo_reqwidth(), w.winfo_reqheight()
                if x and x + ww > W:
                    x, y, rowh = 0, y + rowh + self.gy, 0
                w.place(x=x, y=y)
                x += ww + self.gx
                rowh = max(rowh, wh)
            self.configure(height=max(y + rowh, 1))
        except tk.TclError:
            pass

    def _on_cfg(self, e):
        if e.width != self._lw:
            self._lw = e.width
            self.relayout(e.width)


class ChipGrid(tk.Frame):
    """Кнопки-варианты (сеткой или с переносом строк); выбранный подсвечен."""
    def __init__(self, master, options, var, cols=4, flow=False):
        super().__init__(master, bg=master.cget("bg"))
        self.var, self.btns = var, {}
        host = Flow(self) if flow else self
        if flow:
            host.pack(fill="x")
        for i, o in enumerate(options):
            b = RBtn(host, o, lambda v=o: self.var.set(v), variant="seg_off", height=32,
                     pad=12, font=FN.small_b)
            if flow:
                host.add(b)
            else:
                b.grid(row=i // cols, column=i % cols, sticky="w", padx=(0, px(5)),
                       pady=(0, px(5)))
            self.btns[o] = b
        for c in range(0 if flow else cols):
            self.columnconfigure(c, uniform="chip")
        var.trace_add("write", lambda *a: self._sync())
        self._sync()

    def _sync(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        cur = self.var.get()
        for o, b in self.btns.items():
            b.configure(variant="seg_on" if o == cur else "seg_off")


class ScrollFrame(tk.Frame):
    """Прокручиваемая область: страница «Выпуск» длиннее окна на маленьких экранах."""
    def __init__(self, master, bg=BG):
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview,
                                 style="Dark.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>",
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_all(seq, self._wheel, add="+")

    def _wheel(self, e):
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
            while w is not None and w is not self:
                w = w.master
            if w is None or self.inner.winfo_reqheight() <= self.canvas.winfo_height():
                return
            d = -1 if getattr(e, "num", 0) == 4 else 1 if getattr(e, "num", 0) == 5 \
                else (-1 if e.delta > 0 else 1)
            smooth_scroll(self.canvas, d)
        except (tk.TclError, KeyError):
            pass


class BusyBar(tk.Canvas):
    def __init__(self, master):
        super().__init__(master, height=px(3), bg=LINE, highlightthickness=0, bd=0)
        self._job, self._x = None, 0

    def start(self):
        if self._job is None:
            self._tick()

    def stop(self):
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None
        self.delete("all")

    def _tick(self):
        w = max(self.winfo_width(), 200)
        h = max(self.winfo_height(), px(3))
        self._x = (self._x + 1) % 110
        t = self._x / 110.0
        self.delete("all")
        for off, ln in ((0.0, 0.34), (0.5, 0.16)):
            p = (t + off) % 1.0
            e = p * p * (3 - 2 * p)
            head = -w * 0.2 + e * w * 1.4
            seg, n = w * ln, 12
            for i in range(n):
                a = (i + 1) / n
                self.create_rectangle(head - seg + seg * i / n, 0, head - seg + seg * (i + 1) / n + 1, h,
                                      fill=mix(LINE, ACCENT_H if i == n - 1 else ACCENT, a * a), outline="")
        self._job = self.after(16, self._tick)


_THUMBS = {}


def thumb(path, w, h):
    try:
        st = Path(path).stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns, w, h)
    if key not in _THUMBS:
        try:
            im = Image.open(path).convert("RGB")
        except Exception:
            return None
        _THUMBS[key] = ImageTk.PhotoImage(ImageOps.fit(im, (w, h), Image.Resampling.LANCZOS))
    return _THUMBS[key]


_PLACEHOLDERS = {}


def placeholder(w, h):
    if (w, h) not in _PLACEHOLDERS:
        _PLACEHOLDERS[(w, h)] = ImageTk.PhotoImage(Image.new("RGB", (w, h), "#232328"))
    return _PLACEHOLDERS[(w, h)]


class SceneList(tk.Frame):
    """Лента сцен с миниатюрами и прокруткой."""
    TW, TH = 96, 54

    def __init__(self, master, on_pick):
        super().__init__(master, bg=CARD)
        self.on_pick = on_pick
        self.items, self.scenes, self.folder, self.sel = [], [], None, None
        self.canvas = tk.Canvas(self, bg=CARD, highlightthickness=0, bd=0)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview,
                                 style="Dark.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=CARD)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>",
                        lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_all(seq, self._wheel, add="+")

    def _wheel(self, e):
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
            while w is not None and w is not self:
                w = w.master
            if w is None or self.inner.winfo_reqheight() <= self.canvas.winfo_height():
                return
            d = -1 if getattr(e, "num", 0) == 4 else 1 if getattr(e, "num", 0) == 5 \
                else (-1 if e.delta > 0 else 1)
            smooth_scroll(self.canvas, d)
        except (tk.TclError, KeyError):
            pass

    def set_scenes(self, scenes, folder):
        for w in self.inner.winfo_children():
            w.destroy()
        self.items, self.scenes, self.folder, self.sel = [], scenes, folder, None
        for i, s in enumerate(scenes):
            self.items.append(self._make(i, s))

    def _texts(self, i, s):
        has_img = self.folder and (self.folder / "scenes" / f"{s['id']}.png").exists()
        dur = "авто" if not s.get("duration") else f"{s['duration']:g} с"
        cam = (("2D-мультфильм" if s.get("anim2d") else "Живой кадр") if has_img and has_ai(self.folder, s)
               else EFFECT_LABELS.get(s['effect'], s['effect']))
        meta = (f"{cam}  ·  {dur}" if has_img
                else "нет картинки")
        body = s["narration"].strip() or "(нет текста)"
        if len(body) > 70:
            body = body[:68].rstrip() + "…"
        return f"Сцена {i + 1}", body, meta, has_img

    def _make(self, i, s):
        row = tk.Frame(self.inner, bg=CARD, highlightthickness=1, highlightbackground=BORDER,
                       cursor="hand2")
        row.pack(fill="x", pady=px(3), padx=px(2))
        tw, th = px(self.TW), px(self.TH)
        img = tk.Label(row, bd=0, bg=FIELD)
        img.pack(side="left", padx=px(8), pady=px(8))
        tx = tk.Frame(row, bg=CARD)
        tx.pack(side="left", fill="both", expand=True, padx=(0, px(8)), pady=px(8))
        head = tk.Label(tx, font=FN.small_b, fg=GOLD_TXT, bg=CARD, anchor="w", bd=0)
        body = tk.Label(tx, font=FN.small, fg=MUTED, bg=CARD, anchor="nw", justify="left",
                        wraplength=px(150), height=2, bd=0)
        meta = tk.Label(tx, font=FN.tiny, fg=DIM, bg=CARD, anchor="w", bd=0)
        head.pack(fill="x")
        body.pack(fill="x")
        meta.pack(fill="x")
        item = dict(row=row, img=img, tx=tx, head=head, body=body, meta=meta, tw=tw, th=th)
        for w in (row, img, tx, head, body, meta):
            w.bind("<Button-1>", lambda e, k=i: self.on_pick(k))
        self._fill(item, i, s)
        return item

    def _fill(self, item, i, s):
        h, b, m, has_img = self._texts(i, s)
        item["head"].configure(text=h)
        item["body"].configure(text=b)
        item["meta"].configure(text=m, fg=DIM if has_img else WARN)
        p = (thumb(self.folder / "scenes" / f"{s['id']}.png", item["tw"], item["th"])
             if self.folder else None) or placeholder(item["tw"], item["th"])
        item["img"].configure(image=p)
        item["img"].image = p

    def refresh_item(self, i):
        if 0 <= i < len(self.items):
            self._fill(self.items[i], i, self.scenes[i])

    def _paint(self, i, on):
        it = self.items[i]
        bgc = ACCENT_BG if on else CARD
        it["row"].configure(bg=bgc, highlightbackground=ACCENT if on else BORDER)
        for k in ("tx", "head", "body", "meta"):
            it[k].configure(bg=bgc)

    def select(self, i):
        if self.sel is not None and self.sel < len(self.items):
            self._paint(self.sel, False)
        self.sel = i
        if i is None or not 0 <= i < len(self.items):
            return
        self._paint(i, True)
        self.update_idletasks()
        row = self.items[i]["row"]
        y, h = row.winfo_y(), row.winfo_height()
        top, ch, total = self.canvas.canvasy(0), self.canvas.winfo_height(), self.inner.winfo_height()
        if total > ch:
            if y < top:
                self.canvas.yview_moveto(y / total)
            elif y + h > top + ch:
                self.canvas.yview_moveto((y + h - ch) / total)


# ================================================================ редактор (как в CapCut): движок
STUDIO_FPS = 24
OV_ANIMS = {"Поп (с отскоком)": "pop", "Плавно": "fade", "Снизу вверх": "slide",
            "Печатная машинка": "type", "Без анимации": "none"}
TEXT_STYLES = {"Контур": "outline", "Плашка": "pill", "Тень": "shadow", "Маркер": "mark",
               "Без оформления": "plain"}
SHAPE_KINDS = {"Кружок-обводка": "circle", "Рамка": "rect", "Стрелка": "arrow",
               "Подчёркивание": "underline"}
EXPORT_QUALITY = {"Максимум (CRF 14, медленно)": ("14", "slow"),
                  "Высокое (CRF 18)": ("18", "medium"),
                  "Быстро (CRF 22)": ("22", "veryfast")}
EXPORT_SIZES = {"Как в проекте": 0, "Full HD (1080)": 1080, "2K (1440)": 1440, "4K (2160)": 2160}
OV_TYPE_NAMES = {"text": "Текст", "image": "Фото", "shape": "Фигура", "info": "Инфографика",
                 "photo": "Инфо по фото"}
OV_COLORS = {"text": "#C98A1B", "image": "#3B7DD8", "shape": "#B04A8F", "info": "#2E9E6B",
             "photo": "#2E9E6B"}


def st_dir(folder):
    d = Path(folder) / "studio_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


_PROBE = {}


def probe_media(path):
    """(ширина, высота, длительность) файла; результат запоминается."""
    p = Path(path)
    try:
        key = (str(p), p.stat().st_mtime_ns)
    except OSError:
        return 0, 0, 0.0
    if key not in _PROBE:
        try:
            out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                       "stream=width,height:format=duration", "-of", "json", p])
            j = json.loads(out)
            s = (j.get("streams") or [{}])[0]
            _PROBE[key] = (int(s.get("width") or 0), int(s.get("height") or 0),
                           float((j.get("format") or {}).get("duration") or 0))
        except Exception:
            _PROBE[key] = (0, 0, 0.0)
    return _PROBE[key]


def studio_clip(folder, sid):
    return Path(folder) / "scenes" / f"{sid}.mp4"


def src_len(folder, s):
    c = studio_clip(folder, s["id"])
    if c.exists():
        d = probe_media(c)[2]
        if d > 0:
            return round(d, 3)
    return round(max(scene_len(folder, s), 0.5), 3)


def studio_vertical(folder, proj):
    for s in proj["scenes"]:
        c = studio_clip(folder, s["id"])
        if c.exists():
            w, h, _ = probe_media(c)
            if w and h:
                return h > w
    return bool((proj.get("settings") or {}).get("vertical"))


def seg_dur(g):
    return max((float(g["b"]) - float(g["a"])) / max(float(g.get("speed") or 1.0), 0.05), 0.04)


def studio_total(stt):
    return sum(seg_dur(g) for g in stt["segs"])


def studio_starts(stt):
    out, t = [], 0.0
    for g in stt["segs"]:
        out.append(t)
        t += seg_dur(g)
    return out


def studio_locate(stt, t):
    """Номер отрезка под временем t и его начало."""
    starts = studio_starts(stt)
    for i, g in enumerate(stt["segs"]):
        if t < starts[i] + seg_dur(g) - 1e-6:
            return i, starts[i]
    return (len(starts) - 1, starts[-1]) if starts else (-1, 0.0)


def new_seg(sid, n):
    return {"id": uuid.uuid4().hex[:8], "sid": sid, "a": 0.0, "b": round(n, 3), "n": round(n, 3),
            "speed": 1.0, "vol": 100, "mute": False}


def studio_state(proj):
    stt = proj.get("studio")
    if not isinstance(stt, dict):
        stt = {}
    stt.setdefault("segs", [])
    stt.setdefault("ovs", [])
    stt.setdefault("music", None)
    proj["studio"] = stt
    return stt


def studio_sync(folder, proj, reset=False):
    """Приводит монтаж в соответствие со сценами: новые добавляет, удалённые убирает."""
    stt = studio_state(proj)
    scenes = list(proj["scenes"])
    by = {s["id"]: s for s in scenes}
    if reset or not stt["segs"]:
        stt["segs"] = [new_seg(s["id"], src_len(folder, s)) for s in scenes]
        if stt.get("music") is None:
            cfg = proj.get("settings") or {}
            if cfg.get("music") and Path(cfg["music"]).exists():
                stt["music"] = {"path": cfg["music"], "vol": int(cfg.get("vol", 12)),
                                "duck": bool(cfg.get("duck", True))}
        return stt
    keep = []
    for g in stt["segs"]:
        s = by.get(g["sid"])
        if not s:
            continue
        n = src_len(folder, s)
        old = float(g.get("n") or n)
        full = abs(float(g["a"])) < 0.05 and abs(float(g["b"]) - old) < 0.06
        g["n"] = n
        if full:
            g["a"], g["b"] = 0.0, n
        g["b"] = round(max(min(float(g["b"]), n), 0.1), 3)
        g["a"] = round(max(min(float(g["a"]), g["b"] - 0.1), 0.0), 3)
        keep.append(g)
    have = {g["sid"] for g in keep}
    for i, s in enumerate(scenes):
        if s["id"] in have:
            continue
        at = 0
        for j in range(i - 1, -1, -1):
            idx = [k for k, g in enumerate(keep) if g["sid"] == scenes[j]["id"]]
            if idx:
                at = idx[-1] + 1
                break
        keep.insert(at, new_seg(s["id"], src_len(folder, s)))
    stt["segs"] = keep
    return stt


def _h(*parts):
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:12]


def _atempo(speed):
    chain, s = [], float(speed)
    while s > 2.0:
        chain.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        chain.append("atempo=0.5")
        s /= 0.5
    chain.append(f"atempo={s:.4f}")
    return ",".join(chain)


def studio_proxy(folder, proj, s, vertical):
    """Лёгкая копия сцены для плеера (низкое разрешение). -> (путь, это_готовый_клип)."""
    d = Path(folder) / "scenes"
    clip, png, mp3 = d / f"{s['id']}.mp4", d / f"{s['id']}.png", d / f"{s['id']}.mp3"
    pw, ph = (360, 640) if vertical else (640, 360)
    cd = st_dir(folder)
    if clip.exists():
        out = cd / f"p_{s['id']}_{_h('c', clip.stat().st_mtime_ns, pw)}.mp4"
        if out.exists():
            return out, True
        tmp = out.with_suffix(".tmp.mp4")
        run(["ffmpeg", "-y", "-i", clip, "-vf",
             f"scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph},fps={STUDIO_FPS}",
             "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "96k", "-ar", "44100", "-ac", "2", "-f", "mp4", tmp])
        os.replace(tmp, out)
        return out, True
    if not png.exists():
        return None, False
    dur = max(scene_len(folder, s), 1.0)
    out = cd / f"p_{s['id']}_{_h('d', png.stat().st_mtime_ns, mp3.stat().st_mtime_ns if mp3.exists() else 0, round(dur, 2), pw)}.mp4"
    if out.exists():
        return out, False
    tmp = out.with_suffix(".tmp.mp4")
    aud = ["-i", mp3] if (mp3.exists() and s["narration"].strip()) else \
        ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
    run(["ffmpeg", "-y", "-loop", "1", "-framerate", str(STUDIO_FPS), "-i", png, *aud, "-vf",
         f"scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph},format=yuv420p",
         "-af", "apad", "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "32",
         "-c:a", "aac", "-b:a", "96k", "-ar", "44100", "-ac", "2", "-f", "mp4", tmp])
    os.replace(tmp, out)
    return out, False


def seg_preview_wav(folder, g, proxy):
    """Звук одного отрезка с учётом обрезки, скорости и громкости (моно, для предпросмотра)."""
    cd = st_dir(folder)
    out = cd / f"a_{_h(Path(proxy).name, g['a'], g['b'], g.get('speed', 1), g.get('vol', 100), g.get('mute'))}.wav"
    if out.exists():
        return out
    vol = 0.0 if g.get("mute") else max(0.0, float(g.get("vol", 100))) / 100.0
    tmp = out.with_suffix(".tmp.wav")
    run(["ffmpeg", "-y", "-ss", f"{float(g['a']):.3f}", "-t", f"{float(g['b']) - float(g['a']):.3f}",
         "-i", proxy, "-vn", "-af", f"{_atempo(g.get('speed', 1.0))},volume={vol:.3f},apad",
         "-t", f"{seg_dur(g):.3f}", "-ar", "22050", "-ac", "1", "-c:a", "pcm_s16le", "-f", "wav", tmp])
    os.replace(tmp, out)
    return out


def studio_music_filter(m_idx, vol_pct, duck, total, fade=2.0, src="0:a", out="a"):
    """Фильтр: музыка под голос (с приглушением) -> метка [out]."""
    vol = max(0.0, vol_pct) / 100.0
    ch = f"[{m_idx}:a]volume={vol * (1.6 if duck else 1):.2f}"
    if fade and total > fade * 2:
        ch += f",afade=t=out:st={total - fade:.2f}:d={fade:.1f}"
    if duck:
        return (ch + f"[m];[{src}]asplit=2[v][sc];[m][sc]sidechaincompress=threshold=0.03:ratio=9:"
                f"attack=15:release=450:makeup=1[md];[v][md]amix=inputs=2:duration=first:"
                f"dropout_transition=0:normalize=0[{out}]")
    return (ch + f"[m];[{src}][m]amix=inputs=2:duration=first:dropout_transition=0:"
            f"normalize=0[{out}]")


def build_preview_audio(folder, stt, proxies):
    """Склеивает звук всего монтажа в один файл для проигрывателя. -> путь или None."""
    from concurrent.futures import ThreadPoolExecutor as TPE
    segs = stt["segs"]
    if not segs:
        return None
    parts = []
    with TPE(max_workers=4) as ex:
        futs = []
        for g in segs:
            px_ = proxies.get(g["sid"])
            futs.append(ex.submit(seg_preview_wav, folder, g, px_) if px_ else None)
        for f in futs:
            parts.append(f.result() if f else None)
    cd = st_dir(folder)
    lst = cd / "pv_list.txt"
    items = []
    for g, p in zip(segs, parts):
        if p is None:
            p = cd / f"sil_{int(seg_dur(g) * 100)}.wav"
            if not p.exists():
                run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono", "-t",
                     f"{seg_dur(g):.3f}", "-c:a", "pcm_s16le", p])
        items.append(p)
    lst.write_text("\n".join("file '" + Path(p).as_posix().replace("'", "'\\''") + "'" for p in items),
                   encoding="utf-8")
    raw = cd / "pv_raw.wav"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", raw])
    out = cd / "preview.wav"
    mus = stt.get("music")
    if mus and mus.get("path") and Path(mus["path"]).exists():
        total = studio_total(stt)
        fc = studio_music_filter(1, float(mus.get("vol", 12)), bool(mus.get("duck", True)), total,
                          src="0:a", out="a")
        run(["ffmpeg", "-y", "-i", raw, "-stream_loop", "-1", "-i", mus["path"], "-filter_complex", fc,
             "-map", "[a]", "-t", f"{total:.3f}", "-ar", "22050", "-ac", "1", "-c:a", "pcm_s16le", out])
    else:
        os.replace(raw, out)
    return out


def wav_peaks(path, per_sec=20):
    """Огибающая громкости для рисунка дорожки: список 0..1 по per_sec на секунду."""
    import wave
    import array
    try:
        with wave.open(str(path), "rb") as w:
            sr, n = w.getframerate(), w.getnframes()
            step = max(int(sr / per_sec), 1)
            out = []
            while True:
                buf = w.readframes(step * 400)
                if not buf:
                    break
                a = array.array("h", buf)
                for i in range(0, len(a), step):
                    seg = a[i:i + step]
                    out.append(max(max(seg), -min(seg)) / 32768.0 if seg else 0.0)
            return out
    except Exception:
        return []


class AudioOut:
    """Звук предпросмотра: пишет кусок wav с нужной секунды и проигрывает средствами системы."""
    def __init__(self):
        self.proc = None

    def play(self, wav, start, cache_dir):
        import wave
        self.stop()
        try:
            with wave.open(str(wav), "rb") as w:
                sr = w.getframerate()
                w.setpos(min(int(start * sr), max(w.getnframes() - 1, 0)))
                frames = w.readframes(w.getnframes())
                params = (w.getnchannels(), w.getsampwidth(), sr)
            if not frames:
                return
            sl = Path(cache_dir) / f"slice_{int(time.time() * 1000) % 100000}.wav"
            for old in Path(cache_dir).glob("slice_*.wav"):
                try:
                    old.unlink()
                except OSError:
                    pass
            with wave.open(str(sl), "wb") as o:
                o.setnchannels(params[0])
                o.setsampwidth(params[1])
                o.setframerate(params[2])
                o.writeframes(frames)
            if os.name == "nt":
                import winsound
                winsound.PlaySound(str(sl), winsound.SND_FILENAME | winsound.SND_ASYNC)
            elif sys.platform == "darwin":
                self.proc = subprocess.Popen(["afplay", str(sl)], stderr=subprocess.DEVNULL)
            else:
                for cmd in (["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"],
                            ["paplay"], ["aplay", "-q"]):
                    if shutil.which(cmd[0]):
                        self.proc = subprocess.Popen([*cmd, str(sl)], stderr=subprocess.DEVNULL,
                                                     stdout=subprocess.DEVNULL)
                        break
        except Exception:
            self.proc = None

    def stop(self):
        try:
            if os.name == "nt":
                import winsound
                winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass
        if self.proc is not None:
            try:
                self.proc.terminate()
            except Exception:
                pass
            self.proc = None


# ---------------------------------------------------------------- наложения: рисование
_SPR = {}


def load_rgba(path):
    p = Path(path)
    try:
        key = (str(p), p.stat().st_mtime_ns)
    except OSError:
        return None
    if key not in _SPR:
        if len(_SPR) > 30:
            _SPR.clear()
        try:
            im = ImageOps.exif_transpose(Image.open(p)).convert("RGBA")
            im.thumbnail((2600, 2600))
        except Exception:
            return None
        _SPR[key] = im
    return _SPR[key]


def _rgba(c, a=255):
    c = str(c or "#FFFFFF").lstrip("#")
    try:
        if len(c) == 3:
            c = "".join(ch * 2 for ch in c)
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), a
    except (ValueError, IndexError):
        return 255, 255, 255, a


def ov_anim(kind, t, dur):
    """-> (прозрачность, масштаб, сдвиг вниз в долях высоты)."""
    k_in = max(0.0, min(t / 0.35, 1.0))
    out = 1.0 if t <= dur - 0.25 else max((dur - t) / 0.25, 0.0)
    if kind == "pop":
        return min(t / 0.15, 1.0) * out, _back(t / 0.35), 0.0
    if kind == "fade":
        return k_in * out, 1.0, 0.0
    if kind == "slide":
        return k_in * out, 1.0, (1 - _ease(k_in)) * 0.07
    return out, 1.0, 0.0


def _composite(layer, spr, x, y):
    """alpha_composite с обрезкой по краям (картинка может выходить за кадр)."""
    x, y = int(x), int(y)
    W, H = layer.size
    x0, y0 = max(x, 0), max(y, 0)
    x1, y1 = min(x + spr.width, W), min(y + spr.height, H)
    if x1 <= x0 or y1 <= y0:
        return
    layer.alpha_composite(spr.crop((x0 - x, y0 - y, x1 - x, y1 - y)), (x0, y0))


def _place(layer, spr, cx, cy, alpha, scale):
    if alpha <= 0.01 or scale <= 0.02 or spr is None:
        return
    if abs(scale - 1.0) > 0.005:
        spr = spr.resize((max(1, int(spr.width * scale)), max(1, int(spr.height * scale))),
                         Image.Resampling.BILINEAR)
    if alpha < 0.995:
        spr = spr.copy()
        spr.putalpha(spr.getchannel("A").point(lambda v: int(v * alpha)))
    _composite(layer, spr, cx - spr.width / 2, cy - spr.height / 2)


def _wrap(text, font, maxw):
    lines = []
    for para in str(text).split("\n"):
        cur = ""
        for w in para.split(" "):
            test = (cur + " " + w).strip()
            if cur and font.getlength(test) > maxw:
                lines.append(cur)
                cur = w
            else:
                cur = test
        lines.append(cur)
    return lines or [""]


def text_sprite(ov, t, W, H):
    u = min(W, H) / 1080.0
    size = max(10.0, float(ov.get("size", 64)) * u)
    font = thumb_font(int(size)) if ov.get("font") == "impact" else ui_font(size)
    txt = str(ov.get("text", "")) or " "
    if ov.get("anim") == "type":
        n = int(len(txt) * min(t / max(0.045 * len(txt), 0.3), 1.0) + 0.999)
        txt = txt[:max(n, 0)]
        if not txt.strip():
            return None
    lines = _wrap(txt, font, int(W * 0.86))
    lh = int(size * 1.22)
    tw = max(int(font.getlength(l)) for l in lines)
    style = ov.get("style", "outline")
    pad = int(size * (0.42 if style in ("pill", "mark") else 0.3))
    sw = max(2, int(size * 0.09)) if style == "outline" else 0
    w, h = tw + pad * 2 + sw * 2 + 12, lh * len(lines) + pad * 2 + sw * 2 + 12
    spr = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(spr)
    col = _rgba(ov.get("color", "#FFFFFF"))
    if style == "pill":
        d.rounded_rectangle((6, 6, w - 6, h - 6), radius=int(size * 0.5),
                            fill=_rgba(ov.get("bg", "#14141A"), 238))
    shadow = None
    if style == "shadow":
        shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    y = 6 + pad + sw
    for l in lines:
        x = (w - font.getlength(l)) / 2
        if style == "mark":
            lw = int(font.getlength(l))
            d.rectangle((x - size * 0.15, y + lh * 0.38, x + lw + size * 0.15, y + lh * 0.98),
                        fill=_rgba(ov.get("bg", "#FFD400"), 255))
            d.text((x, y), l, font=font, fill=_rgba(ov.get("color", "#111111")))
        elif style == "outline":
            d.text((x, y), l, font=font, fill=col, stroke_width=sw, stroke_fill=(0, 0, 0, 255))
        elif style == "shadow":
            ImageDraw.Draw(shadow).text((x + size * 0.05, y + size * 0.07), l, font=font,
                                        fill=(0, 0, 0, 220))
            d.text((x, y), l, font=font, fill=col)
        else:
            d.text((x, y), l, font=font, fill=col)
        y += lh
    if shadow is not None:
        shadow = shadow.filter(ImageFilter.GaussianBlur(max(size * 0.05, 1)))
        spr = Image.alpha_composite(shadow, spr)
    return spr


def image_sprite(ov, W, H):
    im = load_rgba(ov.get("path", ""))
    if im is None:
        return None
    u = min(W, H) / 1080.0
    w = max(8, int(W * float(ov.get("scale", 0.4))))
    h = max(8, int(im.height * w / im.width))
    key = ("spr", ov.get("path"), w, h, ov.get("round", 6), ov.get("border", 0),
           bool(ov.get("shadow", True)), int(ov.get("opacity", 100)))
    if key in _SPR:
        return _SPR[key]
    spr = im.resize((w, h), Image.Resampling.LANCZOS)
    r = int(min(w, h) * float(ov.get("round", 6)) / 100.0)
    bw = int(float(ov.get("border", 0)) * u)
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), radius=max(r, 0), fill=255)
    op = max(0, min(int(ov.get("opacity", 100)), 100)) / 100.0
    a = ImageChops.multiply(spr.getchannel("A"), m).point(lambda v: int(v * op))
    spr.putalpha(a)
    pad = int(56 * u) + bw
    out = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    if ov.get("shadow", True):
        sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
        sh.paste((0, 0, 0, int(150 * op)), (pad, pad + int(8 * u)), m)
        out = Image.alpha_composite(out, sh.filter(ImageFilter.GaussianBlur(int(12 * u) + 1)))
    if bw:
        bd = Image.new("RGBA", (w + 2 * bw, h + 2 * bw), (0, 0, 0, 0))
        mb = Image.new("L", bd.size, 0)
        ImageDraw.Draw(mb).rounded_rectangle((0, 0, bd.width - 1, bd.height - 1),
                                             radius=r + bw, fill=255)
        bd.paste(_rgba(ov.get("border_color", "#FFFFFF")), (0, 0), mb)
        out.alpha_composite(bd, (pad - bw, pad - bw))
    out.alpha_composite(spr, (pad, pad))
    if len(_SPR) > 40:
        _SPR.clear()
    _SPR[key] = out
    return out


def shape_sprite(ov, t, W, H):
    u = min(W, H) / 1080.0
    kind = ov.get("kind", "circle")
    col = _rgba(ov.get("color", "#FFD400"))
    th = max(2, int(float(ov.get("thick", 8)) * u))
    k = _ease(t / 0.5)
    ss = 2
    sw, sh = max(int(float(ov.get("w", 0.2)) * W), 12), max(int(float(ov.get("h", 0.2)) * H), 12)
    pad = th * 2 + 10
    if kind == "arrow":
        L = max(sw, 30)
        S = int(L + pad * 2)
        im = Image.new("RGBA", (S * ss, S * ss), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        ang = math.radians(float(ov.get("angle", 45)))
        c = S * ss / 2
        dx, dy = math.cos(ang) * L * ss / 2, math.sin(ang) * L * ss / 2
        tail, head = (c - dx, c - dy), (c + dx, c + dy)
        cur = (tail[0] + (head[0] - tail[0]) * k, tail[1] + (head[1] - tail[1]) * k)
        d.line([tail, cur], fill=col, width=th * ss)
        if k > 0.7:
            hl = th * 3.2 * ss
            for s_ in (-0.5, 0.5):
                a2 = ang + math.pi + s_
                d.line([cur, (cur[0] + math.cos(a2) * hl, cur[1] + math.sin(a2) * hl)], fill=col,
                       width=th * ss)
        return im.resize((S, S), Image.Resampling.LANCZOS)
    S = (sw + pad * 2, sh + pad * 2)
    im = Image.new("RGBA", (S[0] * ss, S[1] * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    box = (pad * ss, pad * ss, (pad + sw) * ss, (pad + sh) * ss)
    if kind == "circle":
        d.arc(box, -90, -90 + 360 * k, fill=col, width=th * ss)
    elif kind == "rect":
        if k > 0.2:
            d.rounded_rectangle(box, radius=int(th * 2 * ss), outline=col, width=th * ss)
    else:
        yy = box[3]
        d.line([(box[0], yy), (box[0] + (box[2] - box[0]) * k, yy)], fill=col, width=th * ss)
    return im.resize(S, Image.Resampling.LANCZOS)


def photo_layer(ov, t, W, H):
    """Карточка с фото, заголовок и выноски с указками на предметы."""
    u = min(W, H) / 1080.0
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    im = load_rgba(ov.get("path", ""))
    if im is None:
        return layer
    dur = float(ov.get("dur", 5))
    cw = int(W * float(ov.get("scale", 0.36)))
    ch = int(im.height * cw / im.width)
    if ch > 0.72 * H:
        ch = int(0.72 * H)
        cw = int(im.width * ch / im.height)
    cw, ch = max(cw, 20), max(ch, 20)
    key = ("card", ov.get("path"), cw, ch, round(u, 3))
    if key not in _SPR:
        bw, r = max(3, int(9 * u)), int(22 * u)
        pad = int(62 * u)
        card = Image.new("RGBA", (cw + 2 * pad, ch + 2 * pad), (0, 0, 0, 0))
        m = Image.new("L", (cw, ch), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, cw - 1, ch - 1), radius=r, fill=255)
        mb = Image.new("L", (cw + 2 * bw, ch + 2 * bw), 0)
        ImageDraw.Draw(mb).rounded_rectangle((0, 0, mb.width - 1, mb.height - 1), radius=r + bw,
                                             fill=255)
        sh = Image.new("RGBA", card.size, (0, 0, 0, 0))
        sh.paste((0, 0, 0, 170), (pad - bw, pad - bw + int(10 * u)), mb)
        card = Image.alpha_composite(card, sh.filter(ImageFilter.GaussianBlur(int(14 * u) + 1)))
        card.paste((252, 252, 248, 255), (pad - bw, pad - bw), mb)
        card.paste(im.resize((cw, ch), Image.Resampling.LANCZOS).convert("RGB"), (pad, pad), m)
        if len(_SPR) > 40:
            _SPR.clear()
        _SPR[key] = (card, pad)
    card, pad = _SPR[key]
    alpha, sc, dy = ov_anim(ov.get("anim", "pop"), t, dur)
    cx, cy = float(ov.get("x", 0.72)) * W, float(ov.get("y", 0.5)) * H + dy * H
    _place(layer, card, cx, cy, alpha, sc)
    left, top = cx - cw * sc / 2, cy - ch * sc / 2
    out_k = 1.0 if t <= dur - 0.25 else max((dur - t) / 0.25, 0.0)
    title = str(ov.get("title", "")).strip()
    if title and alpha > 0.02:
        chip = _pill(title.upper()[:28], ui_font(46 * u), int(24 * u), (212, 175, 55, 255),
                     (23, 18, 10, 255))
        _place(layer, chip, cx, top - chip.height * 0.65, alpha, max(sc, 0.01))
    right_side = cx > W * 0.5
    f = ui_font(40 * u)
    labs = sorted(ov.get("labels") or [], key=lambda l: float(l.get("y", 0.5)))
    taken_y = -1e9
    for i, lab in enumerate(labs[:5]):
        t0 = 0.45 + i * 0.45
        a = (t - t0) / 0.3
        if a <= 0:
            continue
        s2 = _back(a)
        ptx = left + float(lab.get("x", 0.5)) * cw * sc
        pty = top + float(lab.get("y", 0.5)) * ch * sc
        pill = _pill(str(lab.get("text", "")).upper()[:24], f, int(20 * u), (252, 252, 250, 255),
                     (22, 22, 26, 255), (50, 50, 56, 255), max(2, int(3 * u)))
        ey = max(pty - pill.height / 2, taken_y + pill.height * 1.15)
        ey = min(max(ey, 0.03 * H), 0.95 * H - pill.height)
        taken_y = ey
        ex = (left - 0.035 * W - pill.width) if right_side else (left + cw * sc + 0.035 * W)
        ex = max(0.02 * W, min(ex, 0.98 * W - pill.width))
        ax = ex + pill.width if right_side else ex
        ay = ey + pill.height / 2
        d = ImageDraw.Draw(layer)
        lx, ly = ptx + (ax - ptx) * min(s2, 1.0), pty + (ay - pty) * min(s2, 1.0)
        d.line([(ptx, pty), (lx, ly)], fill=(250, 250, 246, int(255 * out_k)), width=max(3, int(5 * u)))
        r1 = int(11 * u)
        d.ellipse((ptx - r1, pty - r1, ptx + r1, pty + r1), fill=(250, 250, 246, int(255 * out_k)),
                  outline=(50, 50, 56, int(255 * out_k)), width=max(2, int(3 * u)))
        _place(layer, pill, ex + pill.width / 2, ey + pill.height / 2, out_k, max(s2, 0.01))
    return layer


def draw_overlay(ov, t, W, H):
    """Слой наложения (RGBA во весь кадр) в момент t от начала наложения; None если не виден."""
    dur = float(ov.get("dur", 3))
    if t < 0 or t > dur:
        return None
    typ = ov.get("type")
    if typ == "photo":
        return photo_layer(ov, t, W, H)
    if typ == "info":
        lay = draw_info_frame(ov.get("info") or {}, t, 0.0, dur, W, H)
        out = 1.0 if t <= dur - 0.25 else max((dur - t) / 0.25, 0.0)
        if out < 0.99:
            lay.putalpha(lay.getchannel("A").point(lambda v: int(v * out)))
        return lay
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    alpha, sc, dy = ov_anim(ov.get("anim", "pop"), t, dur)
    cx, cy = float(ov.get("x", 0.5)) * W, float(ov.get("y", 0.5)) * H + dy * H
    if typ == "text":
        _place(layer, text_sprite(ov, t, W, H), cx, cy, alpha, sc)
    elif typ == "image":
        _place(layer, image_sprite(ov, W, H), cx, cy, alpha, sc)
    elif typ == "shape":
        _place(layer, shape_sprite(ov, t, W, H), cx, cy, alpha if ov.get("kind") != "circle"
               else min(1.0, alpha * 3), 1.0)
    return layer


def ov_static_from(ov):
    """С какого момента кадр наложения не меняется (до затухания); None: меняется всегда."""
    typ = ov.get("type")
    if typ == "info":
        return None
    if typ == "photo":
        return 0.5 + 0.45 * len(ov.get("labels") or []) + 0.5
    if typ == "text" and ov.get("anim") == "type":
        return 0.045 * len(str(ov.get("text", ""))) + 0.5
    return 0.7


def render_overlay_mov(ov, path, W, H, fps=30):
    """Прозрачное видео одного наложения (qtrle): ffmpeg накладывает его на ролик."""
    dur = float(ov.get("dur", 3))
    n = int(dur * fps) + 1
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(fps),
           "-i", "-", "-c:v", "qtrle", str(path)]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE)
    st = ov_static_from(ov)
    last_raw, blank = None, Image.new("RGBA", (W, H), (0, 0, 0, 0)).tobytes()
    try:
        for k in range(n):
            t = k / fps
            if st is not None and st <= t <= dur - 0.3 and last_raw is not None:
                pr.stdin.write(last_raw)
                continue
            lay = draw_overlay(ov, t, W, H)
            last_raw = lay.tobytes() if lay is not None else blank
            pr.stdin.write(last_raw)
        pr.stdin.close()
    except BrokenPipeError:
        pass
    err = pr.stderr.read().decode("utf-8", "ignore")
    if pr.wait() != 0:
        raise RuntimeError("слой наложения не собрался:\n" + err[-600:])


def ai_photo_infographic(akey, photo_path, narration, lang_name="English"):
    """Claude смотрит на фото и сочиняет заголовок и выноски (с указкой на предметы)."""
    im = Image.open(photo_path).convert("RGB")
    im.thumbnail((900, 900))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    txt = claude_vision(
        akey, "You design pop-up infographic cards for short survival/story videos. Return ONLY JSON.",
        f"The viewer hears this narration now: {narration or '(no narration)'}\n"
        "Look at the photo. Make an infographic card for it: a short title (1-3 words, UPPERCASE) and "
        "2-4 callout labels (1-3 words, UPPERCASE) each pointing at a visible object or part. "
        "x and y are 0..1 fractions of the photo width/height where that object is. Labels must help "
        f"the viewer understand the narration. Write all text in {lang_name}.\n"
        'JSON: {"title": str, "labels": [{"text": str, "x": float, "y": float}]}',
        [buf.getvalue()], 700, "инфографика по фото")
    j = parse_json_text(txt)
    labs = []
    for l in (j.get("labels") or [])[:4]:
        try:
            labs.append({"text": str(l["text"])[:24],
                         "x": max(0.04, min(float(l["x"]), 0.96)),
                         "y": max(0.04, min(float(l["y"]), 0.96))})
        except (KeyError, TypeError, ValueError):
            continue
    return {"title": str(j.get("title", ""))[:28], "labels": labs}


# ---------------------------------------------------------------- экспорт в высоком качестве
def _even(v):
    return max(2, int(round(v / 2.0)) * 2)


def studio_export(folder, proj, opts, log=print, prog=None):
    """Собирает итоговый ролик из монтажа: обрезки, скорость, наложения, музыка, высокий битрейт."""
    folder = Path(folder)
    stt = studio_sync(folder, proj)
    segs = stt["segs"]
    if not segs:
        raise RuntimeError("В монтаже нет кадров.")
    scenes = {s["id"]: s for s in proj["scenes"]}
    for g in segs:
        if not studio_clip(folder, g["sid"]).exists():
            i = [s["id"] for s in proj["scenes"]].index(g["sid"]) + 1
            raise RuntimeError(f"У сцены {i} нет готового клипа. Сначала нажмите «Собрать видео» "
                               "на вкладке «Выпуск».")
    cw, ch, _ = probe_media(studio_clip(folder, segs[0]["sid"]))
    fps = int(opts.get("fps", 30))
    short = int(opts.get("short", 0))
    if short:
        k = short / float(min(cw, ch))
        tw, th = _even(cw * k), _even(ch * k)
    else:
        tw, th = _even(cw), _even(ch)
    crf, preset = EXPORT_QUALITY.get(opts.get("quality"), ("14", "slow"))
    codec = opts.get("codec", "h264")
    cd = st_dir(folder)
    total = studio_total(stt)

    def P(frac, text):
        if prog:
            prog(frac, text)
        log(text)

    parts = []
    for i, g in enumerate(segs):
        clip = studio_clip(folder, g["sid"])
        key = _h(clip.stat().st_mtime_ns, g["a"], g["b"], g.get("speed", 1), g.get("vol", 100),
                 g.get("mute"), tw, th, fps)
        out = cd / f"x_{key}.mkv"
        if not out.exists():
            vol = 0.0 if g.get("mute") else max(0.0, float(g.get("vol", 100))) / 100.0
            sp = max(float(g.get("speed", 1.0)), 0.05)
            tmp = out.with_suffix(".tmp.mkv")
            run(["ffmpeg", "-y", "-ss", f"{float(g['a']):.3f}",
                 "-t", f"{float(g['b']) - float(g['a']):.3f}", "-i", clip,
                 "-vf", f"setpts=PTS/{sp:.4f},scale={tw}:{th}:flags=lanczos,fps={fps},format=yuv420p",
                 "-af", f"{_atempo(sp)},volume={vol:.3f},aresample=48000,apad",
                 "-t", f"{seg_dur(g):.3f}", "-c:v", "libx264", "-crf", "12", "-preset", "veryfast",
                 "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", "-f", "matroska", tmp])
            os.replace(tmp, out)
        parts.append(out)
        P(0.45 * (i + 1) / len(segs), f"Экспорт: нарезка {i + 1}/{len(segs)}")
    lst = cd / "ex_list.txt"
    lst.write_text("\n".join("file '" + p.as_posix().replace("'", "'\\''") + "'" for p in parts),
                   encoding="utf-8")
    base = cd / "ex_base.mkv"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", base])

    ovs = sorted([o for o in stt["ovs"] if float(o.get("t0", 0)) < total],
                 key=lambda o: float(o["t0"]))
    movs = []
    for j, ov in enumerate(ovs):
        o = dict(ov)
        o["dur"] = min(float(ov["dur"]), total - float(ov["t0"]))
        mp = cd / f"ex_ov{j}.mov"
        render_overlay_mov(o, mp, tw, th, fps)
        movs.append((o, mp))
        P(0.45 + 0.25 * (j + 1) / max(len(ovs), 1), f"Экспорт: наложение {j + 1}/{len(ovs)}")

    cur = base
    batches = [movs[i:i + 12] for i in range(0, len(movs), 12)] or [[]]
    mus = stt.get("music") if opts.get("music", True) else None
    if mus and not (mus.get("path") and Path(mus["path"]).exists()):
        mus = None
    ext = ".mov" if codec == "prores" else ".mp4"
    name = safe_name(proj.get("title") or "video", 40)
    q = {"Максимум (CRF 14, медленно)": "max", "Высокое (CRF 18)": "high",
         "Быстро (CRF 22)": "fast"}.get(opts.get("quality"), "max")
    out_dir = folder / "exports"
    out_dir.mkdir(exist_ok=True)
    final = Path(opts.get("out") or out_dir / f"{name}_{tw}x{th}_{q}{ext}")
    final.parent.mkdir(parents=True, exist_ok=True)
    for bi, batch in enumerate(batches):
        last = bi == len(batches) - 1
        ins = ["-i", cur]
        fc, prev = [], "0:v"
        for k, (o, mp) in enumerate(batch, 1):
            ins += ["-i", mp]
            t0, t1 = float(o["t0"]), float(o["t0"]) + float(o["dur"])
            fc.append(f"[{k}:v]format=rgba,setpts=PTS-STARTPTS+{t0:.3f}/TB[o{k}]")
            fc.append(f"[{prev}][o{k}]overlay=0:0:eof_action=pass:format=auto:"
                      f"enable='between(t,{t0:.3f},{t1:.3f})'[v{k}]")
            prev = f"v{k}"
        vlab = prev if batch else None
        amap = "0:a"
        if last and mus:
            m_idx = len(batch) + 1
            ins += ["-stream_loop", "-1", "-i", mus["path"]]
            fc.append(studio_music_filter(m_idx, float(mus.get("vol", 12)), bool(mus.get("duck", True)),
                                   total, src="0:a", out="am"))
            amap = "[am]"
        if last and opts.get("loudnorm", True):
            src = amap if amap.startswith("[") else "[0:a]"
            fc.append(f"{src}loudnorm=I=-14:TP=-1.5:LRA=11[aln]")
            amap = "[aln]"
        cmd = ["ffmpeg", "-y", *ins]
        if fc:
            cmd += ["-filter_complex", ";".join(fc)]
        cmd += ["-map", f"[{vlab}]" if vlab else "0:v", "-map", amap]
        if last:
            if codec == "prores":
                cmd += ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le",
                        "-c:a", "pcm_s16le", "-ar", "48000"]
            else:
                cmd += ["-c:v", "libx264", "-preset", preset, "-crf", crf, "-profile:v", "high",
                        "-pix_fmt", "yuv420p", "-g", str(fps * 2), "-bf", "2",
                        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                        "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-movflags", "+faststart"]
            cmd += ["-r", str(fps), "-t", f"{total:.3f}", final]
        else:
            nxt = cd / f"ex_pass{bi}.mkv"
            cmd += ["-c:v", "libx264", "-crf", "10", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-c:a", "pcm_s16le", "-t", f"{total:.3f}", "-f", "matroska", nxt]
            cur = nxt
        P(0.7 + 0.28 * (bi + 1) / len(batches),
          "Экспорт: финальное кодирование (это самый долгий этап)" if last else
          f"Экспорт: накладываю слои {bi + 1}/{len(batches)}")
        run(cmd)
    for f in cd.glob("ex_ov*.mov"):
        f.unlink(missing_ok=True)
    for f in cd.glob("ex_pass*.mkv"):
        f.unlink(missing_ok=True)
    stt["last_export"] = str(final)
    try:
        shutil.copyfile(final, folder / ("final_edit" + ext))
    except Exception:
        pass
    save_project(folder, proj)
    P(1.0, f"ГОТОВО: {final}")
    return final


# ================================================================ редактор (как в CapCut): окно
class HScroll(tk.Canvas):
    """Тонкая полоса прокрутки таймлайна."""
    def __init__(self, master, command):
        super().__init__(master, height=px(10), bg=CARD, highlightthickness=0, bd=0, cursor="hand2")
        self.command, self.lo, self.hi, self._grab = command, 0.0, 1.0, None
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, lo, hi):
        self.lo, self.hi = float(lo), float(hi)
        self._draw()

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 1)
        h = px(10)
        rrect(self, 0, px(2), w, h - px(2), px(3), fill="#1E1E23", outline="")
        if self.hi - self.lo < 0.999:
            rrect(self, self.lo * w, px(2), max(self.hi * w, self.lo * w + px(14)), h - px(2), px(3),
                  fill="#4A4A52", outline="")

    def _press(self, e):
        w = max(self.winfo_width(), 1)
        k = e.x / w
        if self.lo <= k <= self.hi:
            self._grab = k - self.lo
        else:
            self._grab = (self.hi - self.lo) / 2
            self.command(max(0.0, k - self._grab))

    def _drag(self, e):
        w = max(self.winfo_width(), 1)
        if self._grab is not None:
            self.command(max(0.0, e.x / w - self._grab))


class Studio(tk.Frame):
    """Вкладка «Редактор»: плеер, таймлайн с дорожками, наложения, инфографика, экспорт."""
    RULER, LANE, VIDEO, AUD, MUS = 22, 24, 52, 26, 20

    def __init__(self, master, app):
        super().__init__(master, bg=BG)
        self.app = app
        self.proj = self.folder = self.stt = None
        self.t, self.zoom, self.sel = 0.0, 40.0, None
        self.playing, self.vertical = False, False
        self.proxies, self.drafts, self.peaks = {}, set(), []
        self.undo, self.redo, self._last_snap = [], [], 0.0
        self.audio, self.audio_path, self.audio_sig = AudioOut(), None, None
        self.audio_busy = self.audio_stale = self.want_play = False
        self.prep_sig, self.preparing = None, False
        self.gen = self.fgen = 0
        self.fq, self.pending = queue.Queue(maxsize=6), None
        self.last_raw, self.photo, self.ov_boxes = None, None, {}
        self.disp, self.drag, self.pdrag = (640, 360), None, None
        self.thumbs = {}
        self.uq = queue.Queue()
        self._save_job = self._audio_job = self._grab_job = self._redraw_job = None
        self.build_ui()
        self.after(50, self._pump)
        app.bind_all("<KeyPress>", self.on_key, add="+")

    # ------------------------------------------------------------ построение окна
    def build_ui(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        pad, gap = px(24), px(10)
        top = tk.Frame(self, bg=BG)
        top.grid(row=0, column=0, sticky="nsew", padx=pad, pady=(px(12), 0))
        top.columnconfigure(1, weight=1)
        top.rowconfigure(0, weight=1)
        # --- инструменты слева
        lc = card(top)
        lc.grid(row=0, column=0, sticky="nsew", padx=(0, gap))
        lc.configure(width=px(212))
        lc.grid_propagate(False)
        sf = ScrollFrame(lc, bg=CARD)
        sf.pack(fill="both", expand=True)
        self.tools = sf.inner
        self.build_tools(self.tools)
        # --- плеер
        cc = card(top)
        cc.grid(row=0, column=1, sticky="nsew", padx=gap)
        cc.rowconfigure(0, weight=1)
        cc.columnconfigure(0, weight=1)
        self.pv = tk.Canvas(cc, bg="#050507", highlightthickness=0, bd=0)
        self.pv.grid(row=0, column=0, sticky="nsew", padx=px(8), pady=(px(8), 0))
        self.pv_img = self.pv.create_image(0, 0, anchor="center")
        self.pv_msg = self.pv.create_text(0, 0, text="", fill=MUTED, font=FN.base, justify="center")
        self.pv.bind("<Configure>", self.on_pv_size)
        self.pv.bind("<ButtonPress-1>", self.pv_press)
        self.pv.bind("<B1-Motion>", self.pv_drag)
        self.pv.bind("<ButtonRelease-1>", lambda e: setattr(self, "pdrag", None))
        tr = tk.Frame(cc, bg=CARD)
        tr.grid(row=1, column=0, sticky="ew", padx=px(10), pady=px(8))
        self.btn_prev = RBtn(tr, "", lambda: self.step(-1), variant="ghost", height=32, width=36,
                             pad=0, icon="prev")
        self.btn_prev.pack(side="left")
        self.btn_play = RBtn(tr, "", self.toggle_play, variant="primary", height=34, width=46,
                             pad=0, icon="play")
        self.btn_play.pack(side="left", padx=px(4))
        RBtn(tr, "", lambda: self.step(1), variant="ghost", height=32, width=36, pad=0,
             icon="next").pack(side="left")
        self.time_lbl = lbl(tr, "0:00.0 / 0:00.0", FN.mono, MUTED)
        self.time_lbl.pack(side="left", padx=px(12))
        # --- свойства справа
        rc = card(top)
        rc.grid(row=0, column=2, sticky="nsew", padx=(gap, 0))
        rc.configure(width=px(292))
        rc.grid_propagate(False)
        self.psf = ScrollFrame(rc, bg=CARD)
        self.psf.pack(fill="both", expand=True)
        self.pi = self.psf.inner
        # --- панель над таймлайном
        tb = tk.Frame(self, bg=BG)
        tb.grid(row=1, column=0, sticky="ew", padx=pad, pady=(px(8), px(4)))
        for icon, tip, cmd in (("undo", "Отменить (Ctrl+Z)", self.do_undo),
                               ("redo", "Вернуть (Ctrl+Y)", self.do_redo)):
            b = RBtn(tb, "", cmd, variant="secondary", height=32, width=38, pad=0, icon=icon)
            b.pack(side="left", padx=(0, px(5)))
            Tip(b, tip)
        b = RBtn(tb, "Разрезать", self.split, variant="secondary", height=32, pad=12,
                 font=FN.small_b, icon=None)
        b.pack(side="left", padx=(px(8), px(5)))
        Tip(b, "Разрезать кадр там, где стоит маркер (клавиша S)")
        b = RBtn(tb, "Удалить", self.delete_sel, variant="danger", height=32, pad=12,
                 font=FN.small_b)
        b.pack(side="left", padx=(0, px(5)))
        Tip(b, "Удалить выбранное (клавиша Delete)")
        b = RBtn(tb, "Дублировать", self.duplicate_sel, variant="secondary", height=32, pad=12,
                 font=FN.small_b)
        b.pack(side="left", padx=(0, px(14)))
        lbl(tb, "Масштаб", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
        RBtn(tb, "−", lambda: self.set_zoom(self.zoom / 1.35), variant="secondary", height=32,
             width=32, pad=0).pack(side="left")
        RBtn(tb, "+", lambda: self.set_zoom(self.zoom * 1.35), variant="secondary", height=32,
             width=32, pad=0).pack(side="left", padx=(px(4), px(4)))
        RBtn(tb, "Вся лента", self.fit_zoom, variant="ghost", height=32, pad=10,
             font=FN.small_b).pack(side="left")
        self.exp_btn = RBtn(tb, "Экспорт", self.export_dialog, variant="primary", height=34, pad=22)
        self.exp_btn.pack(side="right")
        self.status = lbl(tb, "", FN.small, MUTED)
        self.status.pack(side="right", padx=(0, px(16)))
        b = RBtn(tb, "Окно на весь экран", self.maximize, variant="ghost", height=32, pad=10,
                 font=FN.small_b)
        b.pack(side="right", padx=(0, px(10)))
        # --- таймлайн
        tc = card(self)
        tc.grid(row=2, column=0, sticky="ew", padx=pad, pady=(0, px(10)))
        lw = px(64)
        total_h = px(self.RULER + 3 * (self.LANE + 2) + self.VIDEO + self.AUD + self.MUS + 22)
        self.tl_h = total_h
        row = tk.Frame(tc, bg=CARD)
        row.pack(fill="x", padx=px(6), pady=(px(6), 0))
        self.lab = tk.Canvas(row, width=lw, height=total_h, bg=CARD, highlightthickness=0, bd=0)
        self.lab.pack(side="left")
        self.tl = tk.Canvas(row, height=total_h, bg="#0E0E12", highlightthickness=0, bd=0,
                            xscrollincrement=1)
        self.tl.pack(side="left", fill="x", expand=True)
        self.hs = HScroll(tc, self.scroll_to)
        self.hs.pack(fill="x", padx=px(6), pady=(px(3), px(6)))
        self.tl.bind("<Configure>", lambda e: self.redraw())
        self.tl.bind("<ButtonPress-1>", self.tl_press)
        self.tl.bind("<B1-Motion>", self.tl_drag)
        self.tl.bind("<ButtonRelease-1>", self.tl_release)
        self.tl.bind("<Motion>", self.tl_hover)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.tl.bind(seq, self.tl_wheel)
        self.draw_labels()

    def build_tools(self, f):
        def head(t):
            lbl(f, t, FN.small_b, GOLD_TXT).pack(anchor="w", padx=px(12), pady=(px(12), px(4)))

        def btn(t, cmd, var="secondary"):
            b = RBtn(f, t, cmd, variant=var, height=34, pad=12, font=FN.small_b)
            b.pack(fill="x", padx=px(10), pady=px(3))
            return b
        head("ДОБАВИТЬ НА КАДР")
        btn("Текст", lambda: self.add_ov("text"))
        btn("Фото / картинка…", lambda: self.add_ov("image"))
        btn("Фигура (круг, стрелка)", lambda: self.add_ov("shape"))
        btn("Таймер", lambda: self.add_ov("timer"))
        btn("Счётчик", lambda: self.add_ov("counter"))
        head("ИНФОГРАФИКА С ИИ")
        self.ai_scene_btn = btn("ИИ: подписи на этом кадре", self.ai_scene_info, "primary")
        self.ai_photo_btn = btn("Инфографика по фото…", self.ai_photo, "primary")
        lbl(f, "Выберите кадр на ленте. Для фото Claude придумает заголовок и выноски "
               "с указками.", FN.tiny, DIM, wraplength=px(180), justify="left").pack(
            anchor="w", padx=px(12), pady=(px(2), 0))
        head("МУЗЫКА")
        btn("Выбрать музыку…", self.pick_music)
        self.mus_name = lbl(f, "не выбрана", FN.tiny, MUTED, wraplength=px(180), justify="left")
        self.mus_name.pack(anchor="w", padx=px(12))
        self.mus_vol = tk.IntVar(value=12)
        Slider(f, self.mus_vol, 0, 100, width=170).pack(anchor="w", padx=px(6))
        self.mus_vol.trace_add("write", lambda *a: self.music_changed())
        r = tk.Frame(f, bg=CARD)
        r.pack(fill="x", padx=px(12), pady=px(4))
        self.mus_duck = tk.BooleanVar(value=True)
        Toggle(r, self.mus_duck).pack(side="left")
        lbl(r, "Тише под голос", FN.small, MUTED).pack(side="left", padx=px(8))
        self.mus_duck.trace_add("write", lambda *a: self.music_changed())
        btn("Убрать музыку", self.clear_music, "ghost")
        head("МОНТАЖ")
        btn("Обновить из сцен", lambda: self.reset_from_scenes(False), "ghost")
        btn("Сбросить монтаж", lambda: self.reset_from_scenes(True), "ghost")
        tk.Frame(f, bg=CARD, height=px(12)).pack()

    def draw_labels(self):
        c = self.lab
        c.delete("all")
        y = px(self.RULER) + px(4)
        for i in range(3):
            c.create_text(px(6), y + px(self.LANE) / 2, text="Слой %d" % (i + 1), anchor="w",
                          fill=DIM, font=FN.tiny)
            y += px(self.LANE + 2)
        c.create_text(px(6), y + px(self.VIDEO) / 2 + px(4), text="Видео", anchor="w", fill=MUTED,
                      font=FN.small_b)
        y += px(self.VIDEO + 4)
        c.create_text(px(6), y + px(self.AUD) / 2, text="Голос", anchor="w", fill=MUTED, font=FN.small)
        y += px(self.AUD + 4)
        c.create_text(px(6), y + px(self.MUS) / 2, text="Музыка", anchor="w", fill=MUTED,
                      font=FN.small)

    # ------------------------------------------------------------ вспомогательное
    def _pump(self):
        try:
            while True:
                done, r, e = self.uq.get_nowait()
                try:
                    done(r, e)
                except Exception as ex:
                    self.app.write_log(f"ОШИБКА: {ex}")
        except queue.Empty:
            pass
        try:
            self.after(40, self._pump)
        except tk.TclError:
            pass

    def run_async(self, work, done):
        def go():
            try:
                r, e = work(), None
            except Exception as ex:
                r, e = None, ex
            self.uq.put((done, r, e))
        threading.Thread(target=go, daemon=True).start()

    def say(self, text, color=MUTED):
        self.status.configure(text=text, fg=color)

    def total(self):
        return studio_total(self.stt) if self.stt else 0.0

    def X(self, t):
        return px(8) + t * self.zoom

    def T(self, x):
        return max((x - px(8)) / self.zoom, 0.0)

    def find_seg(self, sid):
        for i, g in enumerate(self.stt["segs"]):
            if g["id"] == sid:
                return i, g
        return -1, None

    def find_ov(self, oid):
        for o in self.stt["ovs"]:
            if o["id"] == oid:
                return o
        return None

    def cur_seg(self):
        i, st = studio_locate(self.stt, self.t)
        return (i, self.stt["segs"][i], st) if i >= 0 else (-1, None, 0.0)

    def scene_of(self, g):
        for s in self.proj["scenes"]:
            if s["id"] == g["sid"]:
                return s
        return None

    # ------------------------------------------------------------ открытие проекта
    def on_show(self):
        app = self.app
        if not app.proj or not app.folder:
            self.proj = self.folder = self.stt = None
            self.pv.itemconfigure(self.pv_img, image="")
            self.pv.itemconfigure(self.pv_msg, text="Сначала создайте или откройте проект\n"
                                                    "(вкладка «Создание»).")
            self.redraw()
            return
        self.pv.itemconfigure(self.pv_msg, text="")
        if app.proj is not self.proj:
            self.proj, self.folder = app.proj, app.folder
            self.undo, self.redo, self.sel, self.t = [], [], None, 0.0
            self.proxies, self.peaks, self.prep_sig = {}, [], None
            self.thumbs = {}
        self.stt = studio_sync(self.folder, self.proj)
        self.t = min(self.t, self.total())
        self.sync_music_ui()
        self.vertical = studio_vertical(self.folder, self.proj)
        self.on_pv_size()
        self.show_props()
        self.redraw()
        self.prepare()

    def prepare(self):
        """Готовит лёгкие копии сцен для плеера и звук монтажа (в фоне)."""
        sig = _h(json.dumps([[s["id"], (studio_clip(self.folder, s["id"]).stat().st_mtime_ns
                                        if studio_clip(self.folder, s["id"]).exists() else 0)]
                             for s in self.proj["scenes"]]), self.vertical)
        if sig == self.prep_sig or self.preparing:
            if self.stt and self.last_raw is None:
                self.grab(self.t)
            return
        self.preparing = True
        folder, proj, vert = self.folder, self.proj, self.vertical
        scenes = list(proj["scenes"])
        n = len(scenes)
        self.say("Готовлю предпросмотр…", WARN)

        def work():
            from concurrent.futures import ThreadPoolExecutor as TPE
            res = {}
            with TPE(max_workers=3) as ex:
                futs = {s["id"]: ex.submit(studio_proxy, folder, proj, s, vert) for s in scenes}
                for sid, f in futs.items():
                    res[sid] = f.result()
            return res

        def done(res, err):
            self.preparing = False
            if err:
                self.say("Предпросмотр не собрался", BAD)
                self.app.write_log(f"ОШИБКА: {err}")
                return
            self.proxies = {k: v[0] for k, v in res.items() if v[0]}
            self.drafts = {k for k, v in res.items() if v[0] and not v[1]}
            self.prep_sig = sig
            self.start_audio_build()
            self.grab(self.t)
            self.redraw()
        self.run_async(work, done)

    def reset_from_scenes(self, hard):
        if not self.stt:
            return
        if hard and not messagebox.askyesno("Редактор", "Сбросить монтаж: вернуть все кадры "
                                            "как в сценах? Наложения останутся."):
            return
        self.snap()
        studio_sync(self.folder, self.proj, reset=hard)
        self.sel = None
        self.after_edit(audio=True)
        self.show_props()

    # ------------------------------------------------------------ отмена / сохранение
    def snap(self):
        if not self.stt:
            return
        self.undo.append(json.dumps(self.stt))
        del self.undo[:-60]
        self.redo.clear()
        self._last_snap = time.time()

    def snap_soft(self):
        if time.time() - self._last_snap > 1.2:
            self.snap()

    def _restore(self, js):
        self.proj["studio"] = json.loads(js)
        self.stt = self.proj["studio"]
        self.sel = None
        self.t = min(self.t, self.total())
        self.sync_music_ui()
        self.after_edit(audio=True)
        self.show_props()

    def do_undo(self):
        if self.undo and self.stt:
            self.redo.append(json.dumps(self.stt))
            self._restore(self.undo.pop())

    def do_redo(self):
        if self.redo and self.stt:
            self.undo.append(json.dumps(self.stt))
            self._restore(self.redo.pop())

    def after_edit(self, audio=False, props=False):
        self.redraw()
        self.refresh()
        if props:
            self.show_props()
        if audio:
            self.audio_stale = True
            if self._audio_job:
                self.after_cancel(self._audio_job)
            self._audio_job = self.after(700, self.start_audio_build)
        if self._save_job:
            self.after_cancel(self._save_job)
        self._save_job = self.after(900, self.save_now)

    def save_now(self):
        self._save_job = None
        if self.folder and self.proj:
            try:
                save_project(self.folder, self.proj)
            except Exception:
                pass

    # ------------------------------------------------------------ звук предпросмотра
    def audio_signature(self):
        if not self.stt:
            return None
        return _h(json.dumps([[g["sid"], g["a"], g["b"], g.get("speed", 1), g.get("vol", 100),
                               g.get("mute")] for g in self.stt["segs"]]),
                  json.dumps(self.stt.get("music")), sorted(str(v) for v in self.proxies.values()))

    def start_audio_build(self):
        self._audio_job = None
        if not self.stt or not self.proxies:
            return
        sig = self.audio_signature()
        if sig == self.audio_sig and self.audio_path:
            self.audio_stale = False
            return
        if self.audio_busy:
            self.audio_stale = True
            return
        self.audio_busy, self.audio_stale = True, False
        folder, stt_copy = self.folder, json.loads(json.dumps(self.stt))
        prox = dict(self.proxies)
        self.say("Готовлю звук…", WARN)

        def work():
            p = build_preview_audio(folder, stt_copy, prox)
            return p, wav_peaks(p) if p else []

        def done(res, err):
            self.audio_busy = False
            if err:
                self.say("Звук не собрался", BAD)
                self.app.write_log(f"ОШИБКА: звук предпросмотра: {err}")
                self.audio_path = None
                if self.want_play:
                    self.want_play = False
                    self.play(silent=True)
                return
            self.audio_path, self.peaks = res
            self.audio_sig = sig
            n = len(self.drafts)
            self.say(f"Черновой предпросмотр ({n} сцен без готового клипа)" if n
                     else "Предпросмотр готов", WARN if n else GOOD)
            self.redraw()
            if self.audio_stale or self.audio_signature() != sig:
                self.start_audio_build()
            elif self.want_play:
                self.want_play = False
                self.play()
        self.run_async(work, done)

    # ------------------------------------------------------------ плеер
    def on_pv_size(self, e=None):
        cw, ch = max(self.pv.winfo_width(), 40), max(self.pv.winfo_height(), 40)
        asp = 9 / 16 if self.vertical else 16 / 9
        w = cw - px(4)
        h = int(w / asp)
        if h > ch - px(4):
            h = ch - px(4)
            w = int(h * asp)
        self.disp = (max(w, 40), max(h, 40))
        self.pv.coords(self.pv_img, cw / 2, ch / 2)
        self.pv.coords(self.pv_msg, cw / 2, ch / 2)
        if self.last_raw is not None and not self.playing:
            self.refresh()

    def pxy(self):
        return (360, 640) if self.vertical else (640, 360)

    def compose(self, raw, t):
        pw, ph = self.pxy()
        dw, dh = self.disp
        if raw is None:
            im = Image.new("RGBA", (dw, dh), (0, 0, 0, 255))
        else:
            im = Image.frombytes("RGB", (pw, ph), raw).resize(
                (dw, dh), Image.Resampling.BILINEAR).convert("RGBA")
        boxes = {}
        for ov in self.stt["ovs"]:
            rel = t - float(ov["t0"])
            if 0 <= rel <= float(ov["dur"]):
                lay = draw_overlay(ov, rel, dw, dh)
                if lay is not None:
                    bb = lay.getbbox()
                    if bb:
                        boxes[ov["id"]] = bb
                    im.alpha_composite(lay)
        self.ov_boxes = boxes
        self.photo = ImageTk.PhotoImage(im.convert("RGB"))
        self.pv.itemconfigure(self.pv_img, image=self.photo)
        self.pv.delete("selbox")
        if self.sel and self.sel[0] == "ov" and self.sel[1] in boxes and not self.playing:
            cw, ch = self.pv.winfo_width(), self.pv.winfo_height()
            x0, y0 = (cw - dw) / 2, (ch - dh) / 2
            b = boxes[self.sel[1]]
            self.pv.create_rectangle(x0 + b[0], y0 + b[1], x0 + b[2], y0 + b[3], outline=ACCENT,
                                     width=2, dash=(4, 3), tags="selbox")

    def refresh(self):
        """Перерисовать текущий кадр (после правки наложений)."""
        if not self.stt:
            return
        if self.last_raw is None and self.proxies:
            self.grab(self.t)
            return
        self.compose(self.last_raw, self.t)
        self.update_time()

    def update_time(self):
        self.time_lbl.configure(text=f"{self.fmt(self.t)} / {self.fmt(self.total())}")

    @staticmethod
    def fmt(t):
        t = max(t, 0.0)
        return f"{int(t // 60)}:{t % 60:04.1f}"

    def grab(self, t):
        """Показать кадр на времени t (один кадр через ffmpeg, последний запрос побеждает)."""
        if self._grab_job:
            self.after_cancel(self._grab_job)
        self._grab_job = self.after(25, lambda: self._grab_now(t))

    def _grab_now(self, t):
        self._grab_job = None
        if not self.stt or not self.stt["segs"]:
            return
        i, g, st = self.cur_seg()
        prox = self.proxies.get(g["sid"]) if g else None
        self.fgen += 1
        gen = self.fgen
        if not prox:
            self.last_raw = None
            self.compose(None, t)
            return
        src = float(g["a"]) + max(t - st, 0.0) * float(g.get("speed", 1.0))
        src = min(src, max(float(g["b"]) - 0.05, float(g["a"])))
        pw, ph = self.pxy()

        def work():
            r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{src:.3f}", "-i", str(prox),
                                "-frames:v", "1", "-vf", f"scale={pw}:{ph}", "-f", "rawvideo",
                                "-pix_fmt", "rgb24", "-"], capture_output=True)
            return r.stdout

        def done(raw, err):
            if gen != self.fgen or self.playing:
                return
            if raw and len(raw) == pw * ph * 3:
                self.last_raw = raw
            self.compose(self.last_raw, t)
            self.update_time()
        self.run_async(work, done)

    def seek(self, t, grab=True):
        t = max(0.0, min(t, self.total()))
        self.t = t
        self.move_playhead()
        self.update_time()
        if self.playing:
            self.stop()
            self.play()
        elif grab:
            self.grab(t)

    def step(self, d):
        self.seek(self.t + d / STUDIO_FPS * 3)

    def toggle_play(self):
        if self.playing:
            self.stop()
        else:
            self.play()

    def play(self, silent=False):
        if not self.stt or not self.stt["segs"] or self.playing:
            return
        if self.t >= self.total() - 0.05:
            self.t = 0.0
        if not silent and (self.audio_busy or self.audio_stale or
                           self.audio_signature() != self.audio_sig):
            self.want_play = True
            self.say("Готовлю звук…", WARN)
            if not self.audio_busy:
                self.start_audio_build()
            return
        self.playing = True
        self.fgen += 1
        self.gen += 1
        gen = self.gen
        self.fq = queue.Queue(maxsize=8)
        self.pending = None
        self.btn_play.configure(variant="secondary")
        self.btn_play._icon = "pause"
        self.btn_play._draw()
        if self.audio_path and not silent:
            self.audio.play(self.audio_path, self.t, st_dir(self.folder))
        self.w0, self.t_start = time.monotonic(), self.t
        segs = json.loads(json.dumps(self.stt["segs"]))
        starts = studio_starts(self.stt)
        prox = dict(self.proxies)
        pw, ph = self.pxy()
        threading.Thread(target=self._reader, args=(gen, self.t, segs, starts, prox, pw, ph),
                         daemon=True).start()
        self.after(5, self.tick)

    def _reader(self, gen, t, segs, starts, prox, pw, ph):
        fs = pw * ph * 3
        q = self.fq
        i = 0
        while i < len(segs) - 1 and t >= starts[i] + seg_dur(segs[i]) - 1e-6:
            i += 1
        black = bytes(fs)
        while i < len(segs) and gen == self.gen:
            g, st = segs[i], starts[i]
            off = max(t - st, 0.0)
            sp = max(float(g.get("speed", 1.0)), 0.05)
            src = float(g["a"]) + off * sp
            rem = float(g["b"]) - src
            p = prox.get(g["sid"])
            if rem > 0.02 and p:
                cmd = ["ffmpeg", "-v", "error", "-ss", f"{src:.3f}", "-t", f"{rem:.3f}", "-i", str(p),
                       "-an", "-vf", f"setpts=PTS/{sp:.4f},fps={STUDIO_FPS},scale={pw}:{ph}",
                       "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
                pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                k = 0
                try:
                    while gen == self.gen:
                        raw = pr.stdout.read(fs)
                        if len(raw) < fs:
                            break
                        ts = st + off + k / STUDIO_FPS
                        k += 1
                        while gen == self.gen:
                            try:
                                q.put((ts, raw), timeout=0.1)
                                break
                            except queue.Full:
                                continue
                finally:
                    try:
                        pr.kill()
                    except Exception:
                        pass
            elif not p:
                n = int(max(seg_dur(g) - off, 0) * STUDIO_FPS)
                for k in range(n):
                    if gen != self.gen:
                        break
                    try:
                        q.put((st + off + k / STUDIO_FPS, black), timeout=0.1)
                    except queue.Full:
                        pass
            i += 1
            t = starts[i] if i < len(segs) else t
        if gen == self.gen:
            try:
                q.put((1e9, None), timeout=1)
            except queue.Full:
                pass

    def tick(self):
        if not self.playing:
            return
        now = self.t_start + (time.monotonic() - self.w0)
        total = self.total()
        latest = None
        while True:
            if self.pending is None:
                try:
                    self.pending = self.fq.get_nowait()
                except queue.Empty:
                    break
            if self.pending[0] >= 1e8:
                break
            if self.pending[0] <= now + 0.002:
                latest, self.pending = self.pending, None
            else:
                break
        self.t = min(now, total)
        if latest is not None:
            self.last_raw = latest[1]
            self.compose(latest[1], self.t)
        self.move_playhead(follow=True)
        self.update_time()
        if now >= total - 0.02:
            self.stop()
            self.t = total
            self.move_playhead()
            self.update_time()
            return
        self.after(12, self.tick)

    def stop(self):
        was = self.playing
        self.playing = False
        self.want_play = False
        self.gen += 1
        self.audio.stop()
        self.btn_play.configure(variant="primary")
        self.btn_play._icon = "play"
        self.btn_play._draw()
        if was:
            self.fgen += 1
            self.grab(self.t)

    def pv_press(self, e):
        """Клик по плееру: выбрать наложение под курсором и перетаскивать его."""
        if not self.stt:
            return
        cw, ch = self.pv.winfo_width(), self.pv.winfo_height()
        dw, dh = self.disp
        x, y = e.x - (cw - dw) / 2, e.y - (ch - dh) / 2
        hit = None
        for ov in reversed(self.stt["ovs"]):
            b = self.ov_boxes.get(ov["id"])
            if b and b[0] <= x <= b[2] and b[1] <= y <= b[3]:
                hit = ov
                break
        if hit is None:
            self.pdrag = None
            return
        self.sel = ("ov", hit["id"])
        self.show_props()
        self.redraw()
        if "x" in hit:
            self.snap()
            self.pdrag = (hit, x, y, float(hit.get("x", 0.5)), float(hit.get("y", 0.5)))
        self.refresh()

    def pv_drag(self, e):
        if not self.pdrag:
            return
        hit, x0, y0, ox, oy = self.pdrag
        cw, ch = self.pv.winfo_width(), self.pv.winfo_height()
        dw, dh = self.disp
        x, y = e.x - (cw - dw) / 2, e.y - (ch - dh) / 2
        hit["x"] = round(max(0.0, min(ox + (x - x0) / dw, 1.0)), 4)
        hit["y"] = round(max(0.0, min(oy + (y - y0) / dh, 1.0)), 4)
        self.refresh()
        self.after_edit_light()

    def after_edit_light(self):
        if self._save_job:
            self.after_cancel(self._save_job)
        self._save_job = self.after(900, self.save_now)

    # ------------------------------------------------------------ таймлайн: рисование
    def thumb_img(self, sid, w, h, cw=None):
        cw = cw or w
        key = (sid, w, h, cw)
        if key not in self.thumbs:
            try:
                im = Image.open(Path(self.folder) / "scenes" / f"{sid}.png").convert("RGB")
                k = max(w / im.width, h / im.height)
                im = im.resize((max(int(im.width * k), w), max(int(im.height * k), h)),
                               Image.Resampling.BILINEAR)
                l, t_ = (im.width - w) // 2, (im.height - h) // 2
                self.thumbs[key] = ImageTk.PhotoImage(im.crop((l, t_, l + cw, t_ + h)))
            except Exception:
                self.thumbs[key] = None
            if len(self.thumbs) > 600:
                self.thumbs = {key: self.thumbs[key]}
        return self.thumbs[key]

    def redraw(self):
        if self._redraw_job:
            self.after_cancel(self._redraw_job)
        self._redraw_job = self.after(8, self._redraw)

    def _redraw(self):
        self._redraw_job = None
        c = self.tl
        c.delete("all")
        stt = self.stt
        vw = max(c.winfo_width(), 100)
        if not stt:
            return
        total = self.total()
        wtot = max(self.X(total) + px(160), vw)
        c.configure(scrollregion=(0, 0, wtot, self.tl_h))
        x_lo = c.canvasx(0) - 40
        x_hi = c.canvasx(vw) + 40
        R, LN, VD, AD, MS = (px(self.RULER), px(self.LANE), px(self.VIDEO), px(self.AUD),
                             px(self.MUS))
        # линейка
        c.create_rectangle(0, 0, wtot, R, fill="#18181C", outline="")
        step = next((s for s in (0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600) if s * self.zoom >= px(64)),
                    900)
        t = math.floor(max(self.T(x_lo), 0) / step) * step
        while self.X(t) < x_hi:
            x = self.X(t)
            c.create_line(x, R - px(7), x, R, fill=DIM)
            c.create_text(x + px(3), R / 2 - 1, text=self.fmt(t) if step >= 1 else f"{t:.1f}",
                          anchor="w", fill=MUTED, font=FN.tiny)
            t += step
        # слои наложений
        y = R + px(4)
        lanes_y = []
        for i in range(3):
            c.create_rectangle(0, y, wtot, y + LN, fill="#131316", outline="")
            lanes_y.append(y)
            y += LN + px(2)
        for ov in stt["ovs"]:
            x0, x1 = self.X(float(ov["t0"])), self.X(float(ov["t0"]) + float(ov["dur"]))
            if x1 < x_lo or x0 > x_hi:
                continue
            ly = lanes_y[min(int(ov.get("lane", 0)), 2)]
            sel = self.sel == ("ov", ov["id"])
            col = OV_COLORS.get(ov["type"], "#555")
            rrect(c, x0, ly + 1, x1, ly + LN - 1, px(5), fill=col,
                  outline=ACCENT if sel else "", width=2 if sel else 1)
            c.create_text(x0 + px(6), ly + LN / 2, anchor="w", fill="#FFFFFF", font=FN.tiny,
                          text=self.ov_title(ov), width=max(x1 - x0 - px(10), 10))
        # видео
        vy = y + px(4)
        self.vy = vy
        starts = studio_starts(stt)
        for i, g in enumerate(stt["segs"]):
            x0, x1 = self.X(starts[i]), self.X(starts[i] + seg_dur(g))
            if x1 < x_lo or x0 > x_hi:
                continue
            sel = self.sel == ("seg", g["id"])
            c.create_rectangle(x0, vy, x1, vy + VD, fill="#22314A" if g["sid"] not in self.drafts
                               else "#3A3320", outline=ACCENT if sel else "#0A0A0C",
                               width=2 if sel else 1)
            tw_ = int(VD * (9 / 16 if self.vertical else 16 / 9))
            th_ = VD - 2
            x = x0 + 1
            n = 0
            while x < x1 - 2 and n < 400:
                cw_ = int(min(tw_, x1 - 1 - x))
                if x + tw_ >= x_lo and x <= x_hi and cw_ >= 2:
                    ph = self.thumb_img(g["sid"], tw_, th_, cw_)
                    if ph is not None:
                        c.create_image(x, vy + 1, anchor="nw", image=ph)
                x += tw_
                n += 1
            sc_i = next((k + 1 for k, s in enumerate(self.proj["scenes"]) if s["id"] == g["sid"]), 0)
            lab = f"{sc_i}  {seg_dur(g):.1f}с" + (f"  ×{float(g.get('speed', 1)):g}"
                                                  if abs(float(g.get("speed", 1)) - 1) > 0.01 else "")
            if g.get("mute"):
                lab += "  🔇"
            c.create_rectangle(x0 + 2, vy + 2, min(x0 + px(8) + len(lab) * px(6), x1 - 2), vy + px(16),
                               fill="#000000", stipple="gray50", outline="")
            c.create_text(x0 + px(5), vy + px(9), text=lab, anchor="w", fill="#FFFFFF", font=FN.tiny)
            if sel:
                for xx in (x0, x1 - px(5)):
                    c.create_rectangle(xx, vy, xx + px(5), vy + VD, fill=ACCENT, outline="")
        self.v_bounds = (vy, vy + VD)
        # голос
        ay = vy + VD + px(4)
        c.create_rectangle(0, ay, wtot, ay + AD, fill="#131316", outline="")
        if self.peaks:
            mid = ay + AD / 2
            x = max(x_lo, self.X(0))
            while x < min(x_hi, self.X(total)):
                k = int(self.T(x) * 20)
                if 0 <= k < len(self.peaks):
                    h = max(self.peaks[k] * (AD - 4) / 2, 0.5)
                    c.create_line(x, mid - h, x, mid + h, fill="#5B8DEF")
                x += 2
        # музыка
        my = ay + AD + px(4)
        c.create_rectangle(0, my, wtot, my + MS, fill="#131316", outline="")
        mus = stt.get("music")
        if mus and mus.get("path"):
            rrect(c, self.X(0), my + 1, self.X(total), my + MS - 1, px(5), fill="#3E7A5E", outline="")
            c.create_text(self.X(0) + px(8), my + MS / 2, anchor="w", fill="#FFFFFF", font=FN.tiny,
                          text="♪ " + os.path.basename(mus["path"]))
        # маркер
        self.ph_h = my + MS + px(4)
        x = self.X(self.t)
        c.create_line(x, 0, x, self.ph_h, fill="#FF5A5A", width=2, tags="ph")
        c.create_polygon(x - px(6), 0, x + px(6), 0, x, px(9), fill="#FF5A5A", outline="", tags="ph")
        self.update_scroll()
        self.update_time()

    def ov_title(self, ov):
        t = ov["type"]
        if t == "text":
            return (ov.get("text") or "Текст").replace("\n", " ")
        if t == "info":
            i = ov.get("info") or {}
            return "Таймер" if i.get("timer") else "Счётчик" if i.get("counter") else "Подписи"
        if t == "photo":
            return "Фото: " + (ov.get("title") or "")
        if t == "image":
            return "Фото " + os.path.basename(ov.get("path", ""))
        return {"circle": "Круг", "rect": "Рамка", "arrow": "Стрелка",
                "underline": "Линия"}.get(ov.get("kind"), "Фигура")

    def move_playhead(self, follow=False):
        c = self.tl
        x = self.X(self.t)
        c.delete("ph")
        h = getattr(self, "ph_h", self.tl_h)
        c.create_line(x, 0, x, h, fill="#FF5A5A", width=2, tags="ph")
        c.create_polygon(x - px(6), 0, x + px(6), 0, x, px(9), fill="#FF5A5A", outline="", tags="ph")
        vw = c.winfo_width()
        left = c.canvasx(0)
        if follow and (x > left + vw * 0.9 or x < left):
            c.xview_moveto(max(x - vw * 0.2, 0) / max(float(c.cget("scrollregion").split()[2]), 1))
            self.redraw()
        self.update_scroll()

    def update_scroll(self):
        try:
            lo, hi = self.tl.xview()
            self.hs.set(lo, hi)
        except tk.TclError:
            pass

    def scroll_to(self, frac):
        try:
            self.tl.xview_moveto(frac)
        except tk.TclError:
            return
        self.redraw()

    def set_zoom(self, z):
        mid = self.T(self.tl.canvasx(self.tl.winfo_width() / 2))
        self.zoom = max(4.0, min(z, 400.0))
        self._redraw()
        wtot = float(self.tl.cget("scrollregion").split()[2]) if self.tl.cget("scrollregion") else 1
        self.tl.xview_moveto(max(self.X(mid) - self.tl.winfo_width() / 2, 0) / max(wtot, 1))
        self.redraw()

    def fit_zoom(self):
        tot = max(self.total(), 1.0)
        self.zoom = max(4.0, min((self.tl.winfo_width() - px(40)) / tot, 400.0))
        self.tl.xview_moveto(0)
        self.redraw()

    def tl_wheel(self, e):
        ctrl = bool(e.state & 0x4)
        up = getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0
        if ctrl:
            self.set_zoom(self.zoom * (1.2 if up else 1 / 1.2))
        else:
            self.tl.xview_scroll(-120 if up else 120, "units")
            self.redraw()

    # ------------------------------------------------------------ таймлайн: мышь
    def hit_test(self, x, y):
        """-> ('seg'|'ov'|'ruler'|None, объект, часть: 'L'|'R'|'M')."""
        R = px(self.RULER)
        if y < R:
            return "ruler", None, "M"
        for ov in reversed(self.stt["ovs"]):
            ly = R + px(4) + min(int(ov.get("lane", 0)), 2) * (px(self.LANE) + px(2))
            x0, x1 = self.X(float(ov["t0"])), self.X(float(ov["t0"]) + float(ov["dur"]))
            if ly <= y <= ly + px(self.LANE) and x0 <= x <= x1:
                return "ov", ov, "L" if x - x0 < px(7) else "R" if x1 - x < px(7) else "M"
        vy0, vy1 = getattr(self, "v_bounds", (0, 0))
        if vy0 <= y <= vy1:
            starts = studio_starts(self.stt)
            for i, g in enumerate(self.stt["segs"]):
                x0, x1 = self.X(starts[i]), self.X(starts[i] + seg_dur(g))
                if x0 <= x <= x1:
                    sel = self.sel == ("seg", g["id"])
                    part = "M"
                    if sel or True:
                        part = "L" if x - x0 < px(7) else "R" if x1 - x < px(7) else "M"
                    return "seg", g, part
        return None, None, "M"

    def tl_hover(self, e):
        if not self.stt:
            return
        kind, obj, part = self.hit_test(self.tl.canvasx(e.x), e.y)
        cur = "sb_h_double_arrow" if kind in ("seg", "ov") and part in ("L", "R") else \
            "fleur" if kind in ("seg", "ov") else "arrow"
        self.tl.configure(cursor=cur)

    def tl_press(self, e):
        if not self.stt:
            return
        self.tl.focus_set()
        x = self.tl.canvasx(e.x)
        kind, obj, part = self.hit_test(x, e.y)
        if kind == "ruler" or kind is None:
            if kind is None:
                self.sel = None
                self.show_props()
                self.redraw()
            self.drag = {"mode": "scrub"}
            if self.playing:
                self.stop()
            self.seek(self.T(x), grab=False)
            self.grab(self.t)
            return
        if self.playing:
            self.stop()
        self.snap()
        if kind == "seg":
            self.sel = ("seg", obj["id"])
            i, _ = self.find_seg(obj["id"])
            starts = studio_starts(self.stt)
            self.drag = {"mode": {"L": "trimL", "R": "trimR", "M": "move"}[part], "obj": obj,
                         "x0": x, "a0": float(obj["a"]), "b0": float(obj["b"]), "i0": i,
                         "start0": starts[i], "moved": False}
        else:
            self.sel = ("ov", obj["id"])
            self.drag = {"mode": {"L": "ovL", "R": "ovR", "M": "ovM"}[part], "obj": obj, "x0": x,
                         "t00": float(obj["t0"]), "d0": float(obj["dur"]), "lane0": int(obj.get("lane", 0)),
                         "y0": e.y, "moved": False}
        self.show_props()
        self.redraw()
        self.after(10, self.refresh)

    def snap_t(self, t, skip=None):
        """Прилипание к маркеру и границам кадров (в пределах 7 пикселей)."""
        cands = [self.t, 0.0] + list(studio_starts(self.stt)) + [self.total()]
        best = min(cands, key=lambda c: abs(c - t))
        return best if abs(best - t) * self.zoom < px(7) else t

    def tl_drag(self, e):
        d = self.drag
        if not d or not self.stt:
            return
        x = self.tl.canvasx(e.x)
        mode = d["mode"]
        if mode == "scrub":
            self.seek(self.T(x), grab=False)
            self.grab(self.t)
            return
        dt = (x - d["x0"]) / self.zoom
        if abs(x - d["x0"]) > 2:
            d["moved"] = True
        g = d["obj"]
        if mode == "trimR":
            sp = max(float(g.get("speed", 1.0)), 0.05)
            g["b"] = round(max(min(d["b0"] + dt * sp, float(g["n"])), float(g["a"]) + 0.2), 3)
        elif mode == "trimL":
            sp = max(float(g.get("speed", 1.0)), 0.05)
            g["a"] = round(min(max(d["a0"] + dt * sp, 0.0), float(g["b"]) - 0.2), 3)
        elif mode == "move":
            starts = studio_starts(self.stt)
            cx = d["start0"] + dt + seg_dur(g) / 2
            segs = [s for s in self.stt["segs"] if s is not g]
            pos, acc = 0, 0.0
            for s in segs:
                if cx > acc + seg_dur(s) / 2:
                    pos += 1
                acc += seg_dur(s)
            self.stt["segs"] = segs[:pos] + [g] + segs[pos:]
        elif mode == "ovM":
            g["t0"] = round(max(self.snap_t(d["t00"] + dt), 0.0), 3)
            end = self.snap_t(g["t0"] + float(g["dur"]))
            if abs(end - (g["t0"] + float(g["dur"]))) * self.zoom < px(7) and end > g["t0"]:
                g["t0"] = round(max(end - float(g["dur"]), 0.0), 3)
            R = px(self.RULER)
            g["lane"] = max(0, min(2, int(d["lane0"] + round((e.y - d["y0"]) / (px(self.LANE) + px(2))))))
        elif mode == "ovL":
            nt = max(min(self.snap_t(d["t00"] + dt), d["t00"] + d["d0"] - 0.3), 0.0)
            g["t0"] = round(nt, 3)
            g["dur"] = round(d["d0"] - (nt - d["t00"]), 3)
        elif mode == "ovR":
            g["dur"] = round(max(self.snap_t(d["t00"] + d["d0"] + dt) - d["t00"], 0.3), 3)
        self.redraw()
        self.after_edit_light()

    def tl_release(self, e):
        d = self.drag
        self.drag = None
        if not d or d["mode"] == "scrub" or not self.stt:
            return
        if not d["moved"]:
            if self.undo:
                self.undo.pop()
            if d["mode"] in ("move", "trimL", "trimR", "ovM", "ovL", "ovR"):
                self.seek_to_obj(d)
            return
        self.after_edit(audio=d["mode"] in ("trimL", "trimR", "move"), props=True)
        self.total_changed()

    def seek_to_obj(self, d):
        g = d["obj"]
        if "sid" in g:
            i, _ = self.find_seg(g["id"])
            if i >= 0:
                t = studio_starts(self.stt)[i]
                if not (t <= self.t < t + seg_dur(g)):
                    self.seek(t + 0.01)
        else:
            if not (float(g["t0"]) <= self.t <= float(g["t0"]) + float(g["dur"])):
                self.seek(float(g["t0"]) + 0.01)

    def total_changed(self):
        self.t = min(self.t, self.total())
        self.refresh()

    # ------------------------------------------------------------ клавиши
    def on_key(self, e):
        if not self.winfo_viewable() or not self.stt:
            return
        w = self.app.focus_get()
        if isinstance(w, (tk.Entry, tk.Text, ttk.Combobox)):
            return
        ks, ctrl = e.keysym, bool(e.state & 0x4)
        if ks == "space":
            self.toggle_play()
        elif ks in ("Delete", "BackSpace"):
            self.delete_sel()
        elif ks in ("s", "S", "Cyrillic_yeru", "Cyrillic_YERU") and not ctrl:
            self.split()
        elif ctrl and ks in ("z", "Z", "Cyrillic_ya", "Cyrillic_YA"):
            self.do_undo()
        elif ctrl and ks in ("y", "Y", "Cyrillic_en", "Cyrillic_EN"):
            self.do_redo()
        elif ks == "Left":
            self.seek(self.t - (1.0 if e.state & 0x1 else 1 / STUDIO_FPS))
        elif ks == "Right":
            self.seek(self.t + (1.0 if e.state & 0x1 else 1 / STUDIO_FPS))
        elif ks == "Home":
            self.seek(0)
        elif ks == "End":
            self.seek(self.total())
        else:
            return
        return "break"

    def maximize(self):
        try:
            self.app.state("zoomed")
        except tk.TclError:
            try:
                self.app.attributes("-zoomed", True)
            except tk.TclError:
                self.app.geometry(f"{self.app.winfo_screenwidth()}x{self.app.winfo_screenheight()}+0+0")

    # ------------------------------------------------------------ правки кадров
    def split(self):
        if not self.stt:
            return
        i, g, st = self.cur_seg()
        if g is None:
            return
        src = float(g["a"]) + (self.t - st) * float(g.get("speed", 1.0))
        if not (float(g["a"]) + 0.15 < src < float(g["b"]) - 0.15):
            self.say("Поставьте маркер внутри кадра (не у самого края)", WARN)
            return
        self.snap()
        g2 = dict(g)
        g2["id"] = uuid.uuid4().hex[:8]
        g["b"] = round(src, 3)
        g2["a"] = round(src, 3)
        self.stt["segs"].insert(i + 1, g2)
        self.sel = ("seg", g2["id"])
        self.after_edit(audio=True, props=True)

    def delete_sel(self):
        if not self.stt or not self.sel:
            return
        self.snap()
        if self.sel[0] == "seg":
            if len(self.stt["segs"]) <= 1:
                self.say("Нельзя удалить последний кадр", WARN)
                self.undo.pop()
                return
            self.stt["segs"] = [g for g in self.stt["segs"] if g["id"] != self.sel[1]]
        else:
            self.stt["ovs"] = [o for o in self.stt["ovs"] if o["id"] != self.sel[1]]
        self.sel = None
        self.t = min(self.t, self.total())
        self.after_edit(audio=True, props=True)
        self.total_changed()

    def duplicate_sel(self):
        if not self.stt or not self.sel:
            return
        self.snap()
        if self.sel[0] == "seg":
            i, g = self.find_seg(self.sel[1])
            g2 = dict(g)
            g2["id"] = uuid.uuid4().hex[:8]
            self.stt["segs"].insert(i + 1, g2)
            self.sel = ("seg", g2["id"])
        else:
            o = self.find_ov(self.sel[1])
            o2 = json.loads(json.dumps(o))
            o2["id"] = uuid.uuid4().hex[:8]
            o2["t0"] = round(float(o["t0"]) + float(o["dur"]), 3)
            self.stt["ovs"].append(o2)
            self.sel = ("ov", o2["id"])
        self.after_edit(audio=True, props=True)

    # ------------------------------------------------------------ наложения
    def free_lane(self, t0, dur):
        for lane in range(3):
            if all(int(o.get("lane", 0)) != lane or float(o["t0"]) >= t0 + dur or
                   float(o["t0"]) + float(o["dur"]) <= t0 for o in self.stt["ovs"]):
                return lane
        return 2

    def new_ov(self, typ, **kw):
        i, g, st = self.cur_seg()
        t0 = round(self.t, 2)
        dur = float(kw.pop("dur", 3.0))
        o = {"id": uuid.uuid4().hex[:8], "type": typ, "t0": t0, "dur": dur, "anim": "pop"}
        o.update(kw)
        o["lane"] = self.free_lane(t0, dur)
        self.stt["ovs"].append(o)
        self.sel = ("ov", o["id"])
        return o

    def add_ov(self, kind):
        if not self.stt:
            messagebox.showinfo("Редактор", "Сначала откройте проект.")
            return
        self.snap()
        if kind == "text":
            self.new_ov("text", text="Ваш текст", x=0.5, y=0.82, size=72, color="#FFFFFF",
                        style="outline", font="bold")
        elif kind == "image":
            p = filedialog.askopenfilename(filetypes=[("Изображения", "*.png *.jpg *.jpeg *.webp")])
            if not p:
                self.undo.pop()
                return
            self.new_ov("image", path=self.copy_media(p), x=0.75, y=0.3, scale=0.3, round=6,
                        border=0, shadow=True, opacity=100, dur=4.0)
        elif kind == "shape":
            self.new_ov("shape", kind="circle", x=0.5, y=0.5, w=0.22, h=0.3, color="#FFD400",
                        thick=9, angle=45, dur=3.0)
        elif kind == "timer":
            self.new_ov("info", info={"timer": {"from": "00:00", "to": "00:10", "label": ""}}, dur=5.0)
        elif kind == "counter":
            self.new_ov("info", info={"counter": {"label": "Вода", "from": 0, "to": 100, "unit": "л"}},
                        dur=5.0)
        self.after_edit(props=True)

    def copy_media(self, p):
        d = Path(self.folder) / "studio_media"
        d.mkdir(exist_ok=True)
        dst = d / f"{uuid.uuid4().hex[:6]}_{Path(p).name}"
        try:
            shutil.copyfile(p, dst)
            return str(dst)
        except OSError:
            return str(p)

    # ------------------------------------------------------------ ИИ-инфографика
    def seg_window(self):
        """Окно по времени для инфографики: кадр под маркером (или выбранный)."""
        i, g, st = self.cur_seg()
        if self.sel and self.sel[0] == "seg":
            j, gg = self.find_seg(self.sel[1])
            if gg:
                g, st = gg, studio_starts(self.stt)[j]
        return g, st

    def ai_scene_info(self):
        if not self.stt:
            return
        akey = self.app.akey.get().strip()
        if not akey:
            messagebox.showerror("Редактор", "Для ИИ вставьте ключ Anthropic в окне «Ключи API».")
            self.app.show_settings()
            return
        g, st = self.seg_window()
        s = self.scene_of(g) if g else None
        if not s:
            return
        folder = self.folder
        self.say("ИИ смотрит на кадр…", WARN)
        self.ai_scene_btn.configure(state="disabled")

        def work():
            return auto_info(akey, folder, s)

        def done(res, err):
            self.ai_scene_btn.configure(state="normal")
            if err:
                self.say("ИИ не ответил", BAD)
                messagebox.showerror("Редактор", f"Не получилось: {err}")
                return
            labs, hl = res
            if not labs:
                self.say("ИИ не нашёл подходящих предметов", WARN)
                return
            self.snap()
            self.t = st + 0.01
            self.new_ov("info", info={"labels": labs}, dur=min(max(seg_dur(g), 2.5), 8.0))
            self.after_edit(props=True)
            self.seek(self.t)
            self.say("Подписи добавлены. Их можно править справа", GOOD)
        self.run_async(work, done)

    def ai_photo(self):
        if not self.stt:
            return
        akey = self.app.akey.get().strip()
        if not akey:
            messagebox.showerror("Редактор", "Для ИИ вставьте ключ Anthropic в окне «Ключи API».")
            self.app.show_settings()
            return
        p = filedialog.askopenfilename(title="Фото для инфографики",
                                       filetypes=[("Изображения", "*.png *.jpg *.jpeg *.webp")])
        if not p:
            return
        g, st = self.seg_window()
        s = self.scene_of(g) if g else None
        narr = plain_text(s["narration"], migrate_cast(self.proj)) if s else ""
        lang = self.proj.get("lang") or "English"
        media = self.copy_media(p)
        self.say("Claude изучает фото…", WARN)
        self.ai_photo_btn.configure(state="disabled")

        def work():
            return ai_photo_infographic(akey, media, narr, str(lang))

        def done(res, err):
            self.ai_photo_btn.configure(state="normal")
            if err:
                self.say("ИИ не ответил", BAD)
                messagebox.showerror("Редактор", f"Не получилось: {err}")
                return
            self.snap()
            if g:
                self.t = st + 0.01
            self.new_ov("photo", path=media, title=res["title"], labels=res["labels"], x=0.74,
                        y=0.5, scale=0.36, dur=min(max(seg_dur(g) if g else 5, 3.5), 9.0))
            self.after_edit(props=True)
            self.seek(self.t)
            self.say("Инфографика готова. Двигайте карточку мышкой в плеере", GOOD)
        self.run_async(work, done)

    # ------------------------------------------------------------ музыка
    def sync_music_ui(self):
        m = (self.stt or {}).get("music")
        self._mus_lock = True
        self.mus_name.configure(text=os.path.basename(m["path"]) if m and m.get("path") else "не выбрана")
        self.mus_vol.set(int(m.get("vol", 12)) if m else 12)
        self.mus_duck.set(bool(m.get("duck", True)) if m else True)
        self._mus_lock = False

    def pick_music(self):
        if not self.stt:
            return
        p = filedialog.askopenfilename(filetypes=[("Аудио", "*.mp3 *.wav *.m4a *.aac *.ogg")])
        if p:
            self.snap()
            self.stt["music"] = {"path": p, "vol": int(self.mus_vol.get()),
                                 "duck": bool(self.mus_duck.get())}
            self.sync_music_ui()
            self.after_edit(audio=True)

    def clear_music(self):
        if self.stt and self.stt.get("music"):
            self.snap()
            self.stt["music"] = None
            self.sync_music_ui()
            self.after_edit(audio=True)

    def music_changed(self):
        if getattr(self, "_mus_lock", True) or not self.stt or not self.stt.get("music"):
            return
        self.snap_soft()
        self.stt["music"]["vol"] = int(self.mus_vol.get())
        self.stt["music"]["duck"] = bool(self.mus_duck.get())
        self.after_edit(audio=True)

    # ------------------------------------------------------------ панель свойств
    def clear_props(self):
        for w in self.pi.winfo_children():
            w.destroy()

    def p_head(self, text, sub=""):
        lbl(self.pi, text, FN.h3).pack(anchor="w", padx=px(14), pady=(px(14), 0))
        if sub:
            lbl(self.pi, sub, FN.small, MUTED, wraplength=px(250), justify="left").pack(
                anchor="w", padx=px(14), pady=(px(2), 0))

    def p_title(self, text):
        lbl(self.pi, text, FN.small, MUTED).pack(anchor="w", padx=px(14), pady=(px(10), px(3)))

    def p_btn(self, text, cmd, var="secondary"):
        b = RBtn(self.pi, text, cmd, variant=var, height=32, pad=12, font=FN.small_b)
        b.pack(fill="x", padx=px(12), pady=px(3))
        return b

    def p_slider(self, obj, key, lo, hi, title, mult=1.0, after=None):
        self.p_title(title)
        var = tk.IntVar(value=int(round(float(obj.get(key, lo / mult)) * mult)))
        Slider(self.pi, var, lo, hi, width=250).pack(anchor="w", padx=px(8))

        def ch(*a):
            try:
                v = var.get()
            except tk.TclError:
                return
            self.snap_soft()
            obj[key] = round(v / mult, 4) if mult != 1.0 else v
            if after:
                after()
            self.refresh()
            self.redraw()
            self.after_edit_light()
        var.trace_add("write", ch)

    def p_entry(self, obj, key, title, kind="str", after=None, width=10):
        self.p_title(title)
        e = make_entry(self.pi)
        e.insert(0, str(obj.get(key, "")))
        e.pack(fill="x", padx=px(14), ipady=px(5))

        def commit(ev=None):
            v = e.get().strip()
            try:
                if kind == "float":
                    v = round(float(v.replace(",", ".")), 3)
            except ValueError:
                e.delete(0, "end")
                e.insert(0, str(obj.get(key, "")))
                return
            if obj.get(key) == v:
                return
            self.snap()
            obj[key] = v
            if after:
                after()
            self.after_edit(audio=kind == "float" and "sid" in obj, props=False)
        e.bind("<Return>", commit)
        e.bind("<FocusOut>", commit)
        return e

    def p_combo(self, obj, key, mapping, title, after=None):
        self.p_title(title)
        inv = {v: k for k, v in mapping.items()}
        var = tk.StringVar(value=inv.get(obj.get(key), list(mapping)[0]))
        cb = ttk.Combobox(self.pi, values=list(mapping), textvariable=var, state="readonly",
                          style="Dark.TCombobox", font=FN.base)
        cb.pack(fill="x", padx=px(14))

        def ch(ev=None):
            self.snap()
            obj[key] = mapping[var.get()]
            if after:
                after()
            self.refresh()
            self.redraw()
            self.after_edit_light()
        cb.bind("<<ComboboxSelected>>", ch)

    def p_color(self, obj, key, title):
        from tkinter import colorchooser
        self.p_title(title)
        row = tk.Frame(self.pi, bg=CARD)
        row.pack(fill="x", padx=px(14))
        sw = tk.Canvas(row, width=px(34), height=px(26), highlightthickness=1,
                       highlightbackground=BORDER, bg=obj.get(key, "#FFFFFF"))
        sw.pack(side="left")

        def pick():
            c = colorchooser.askcolor(color=obj.get(key, "#FFFFFF"), parent=self.app)[1]
            if c:
                self.snap()
                obj[key] = c
                sw.configure(bg=c)
                self.refresh()
                self.after_edit_light()
        RBtn(row, "Выбрать цвет", pick, variant="secondary", height=30, pad=12,
             font=FN.small_b).pack(side="left", padx=px(8))

    def p_text(self, obj, key, title, height=3, after=None):
        self.p_title(title)
        t = make_text(self.pi, height)
        t.pack(fill="x", padx=px(14))
        t.insert("1.0", obj.get(key, ""))

        def ch(ev=None):
            v = t.get("1.0", "end").strip("\n")
            if v != obj.get(key, ""):
                self.snap_soft()
                obj[key] = v
                if after:
                    after()
                self.refresh()
                self.redraw()
                self.after_edit_light()
        t.bind("<KeyRelease>", ch)

    def show_props(self):
        self.clear_props()
        if not self.stt:
            lbl(self.pi, "Откройте проект", FN.base, MUTED).pack(padx=px(14), pady=px(14))
            return
        sel = self.sel
        if sel and sel[0] == "seg":
            i, g = self.find_seg(sel[1])
            if g:
                return self.props_seg(i, g)
        if sel and sel[0] == "ov":
            o = self.find_ov(sel[1])
            if o:
                return self.props_ov(o)
        self.p_head("Редактор", "Нажмите на кадр или слой на ленте, чтобы править. Тяните края "
                                "кадра, чтобы обрезать, а середину, чтобы переставить.")
        for t in ("Пробел: пуск / пауза", "S: разрезать под маркером", "Delete: удалить",
                  "Ctrl+Z / Ctrl+Y: отмена", "Колесо: прокрутка, Ctrl+колесо: масштаб",
                  "Стрелки: по кадрам (Shift: по секунде)"):
            lbl(self.pi, "·  " + t, FN.small, MUTED).pack(anchor="w", padx=px(14), pady=px(1))
        self.p_title("Итог")
        lbl(self.pi, f"Кадров: {len(self.stt['segs'])}   Слоёв: {len(self.stt['ovs'])}\n"
                     f"Длительность: {self.fmt(self.total())}", FN.base).pack(anchor="w", padx=px(14))
        self.p_btn("Экспорт в высоком качестве", self.export_dialog, "primary")

    def props_seg(self, i, g):
        s = self.scene_of(g)
        n = next((k + 1 for k, x in enumerate(self.proj["scenes"]) if x["id"] == g["sid"]), 0)
        txt = plain_text(s["narration"], migrate_cast(self.proj)) if s else ""
        self.p_head(f"Кадр {i + 1}  (сцена {n})", (txt[:110] + "…") if len(txt) > 110 else txt)
        if g["sid"] in self.drafts:
            lbl(self.pi, "Это черновик: у сцены нет готового клипа. В экспорте нужны субтитры и "
                         "эффекты, их соберёт кнопка «Собрать видео» на вкладке «Выпуск».", FN.tiny,
                WARN, wraplength=px(250), justify="left").pack(anchor="w", padx=px(14), pady=(px(6), 0))
        lbl(self.pi, f"Длительность на ленте: {seg_dur(g):.2f} с", FN.small, MUTED).pack(
            anchor="w", padx=px(14), pady=(px(8), 0))
        self.p_entry(g, "a", "Начало фрагмента, с", "float")
        self.p_entry(g, "b", f"Конец фрагмента, с  (до {float(g['n']):g})", "float")
        self.p_title("Скорость")
        sv = tk.StringVar(value=f"{float(g.get('speed', 1)):g}")
        seg = Segmented(self.pi, ["0.5", "0.75", "1", "1.25", "1.5", "2", "3"], sv,
                        {"0.5": "½×", "0.75": "¾×", "1": "1×", "1.25": "1.25", "1.5": "1.5×",
                         "2": "2×", "3": "3×"})
        seg.pack(anchor="w", padx=px(10))
        for b in seg.btns.values():
            b.configure(height=28) if False else None

        def sp(*a):
            try:
                v = float(sv.get())
            except ValueError:
                return
            if abs(v - float(g.get("speed", 1))) > 1e-6:
                self.snap()
                g["speed"] = v
                self.after_edit(audio=True)
                self.total_changed()
        sv.trace_add("write", sp)
        self.p_slider(g, "vol", 0, 200, "Громкость кадра, %", 1.0, None)
        r = tk.Frame(self.pi, bg=CARD)
        r.pack(fill="x", padx=px(14), pady=px(6))
        mv = tk.BooleanVar(value=bool(g.get("mute")))
        Toggle(r, mv).pack(side="left")
        lbl(r, "Выключить звук кадра", FN.small, MUTED).pack(side="left", padx=px(8))

        def mu(*a):
            self.snap()
            g["mute"] = bool(mv.get())
            self.after_edit(audio=True)
        mv.trace_add("write", mu)
        self.p_btn("Разрезать под маркером", self.split)
        self.p_btn("Дублировать", self.duplicate_sel)
        self.p_btn("Удалить кадр", self.delete_sel, "danger")

    def props_ov(self, o):
        t = o["type"]
        self.p_head(OV_TYPE_NAMES.get(t, "Наложение"), "Перетаскивайте прямо в плеере.")
        self.p_entry(o, "t0", "Появляется на, с", "float", after=lambda: None)
        self.p_entry(o, "dur", "Длительность, с", "float")
        if t != "shape" or o.get("kind") != "arrow":
            self.p_combo(o, "anim", OV_ANIMS, "Анимация")
        if t == "text":
            self.p_text(o, "text", "Текст")
            self.p_slider(o, "size", 20, 220, "Размер")
            self.p_color(o, "color", "Цвет текста")
            self.p_combo(o, "style", TEXT_STYLES, "Оформление")
            self.p_combo(o, "font", {"Жирный": "bold", "Impact": "impact"}, "Шрифт")
        elif t == "image":
            self.p_slider(o, "scale", 5, 100, "Размер, % ширины кадра", 100.0)
            self.p_slider(o, "round", 0, 50, "Скругление")
            self.p_slider(o, "border", 0, 30, "Рамка")
            self.p_slider(o, "opacity", 5, 100, "Прозрачность, %")
        elif t == "shape":
            self.p_combo(o, "kind", SHAPE_KINDS, "Фигура", after=lambda: self.show_props())
            self.p_color(o, "color", "Цвет")
            self.p_slider(o, "thick", 2, 30, "Толщина")
            self.p_slider(o, "w", 3, 90, "Ширина (длина), %", 100.0)
            if o.get("kind") != "arrow":
                self.p_slider(o, "h", 3, 90, "Высота, %", 100.0)
            else:
                self.p_slider(o, "angle", 0, 360, "Направление, °")
        elif t == "info":
            info = o.setdefault("info", {})
            if info.get("timer") is not None:
                tm = info["timer"]
                self.p_entry(tm, "label", "Подпись таймера")
                self.p_entry(tm, "from", "Таймер от (мм:сс)")
                self.p_entry(tm, "to", "Таймер до (мм:сс)")
            elif info.get("counter") is not None:
                ct = info["counter"]
                self.p_entry(ct, "label", "Название")
                self.p_entry(ct, "from", "От", "float")
                self.p_entry(ct, "to", "До", "float")
                self.p_entry(ct, "unit", "Единица")
            else:
                self.p_title("Подписи: «ТЕКСТ | x y» (точка на кадре в %)")
                tx = make_text(self.pi, 5)
                tx.pack(fill="x", padx=px(14))
                tx.insert("1.0", labels_to_text(info.get("labels")))

                def lab(ev=None):
                    self.snap_soft()
                    info["labels"] = text_to_labels(tx.get("1.0", "end"))
                    self.refresh()
                    self.after_edit_light()
                tx.bind("<KeyRelease>", lab)
        elif t == "photo":
            self.p_entry(o, "title", "Заголовок")
            self.p_title("Выноски: «ТЕКСТ | x y» (точка на фото в %)")
            tx = make_text(self.pi, 5)
            tx.pack(fill="x", padx=px(14))
            tx.insert("1.0", labels_to_text(o.get("labels")))

            def lab2(ev=None):
                self.snap_soft()
                o["labels"] = text_to_labels(tx.get("1.0", "end"))
                self.refresh()
                self.after_edit_light()
            tx.bind("<KeyRelease>", lab2)
            self.p_slider(o, "scale", 10, 80, "Размер карточки, %", 100.0)
            self.p_btn("ИИ: придумать заново", lambda: self.ai_redo_photo(o))
        if "x" in o and t != "info":
            self.p_slider(o, "x", 0, 100, "Положение по горизонтали, %", 100.0)
            self.p_slider(o, "y", 0, 100, "Положение по вертикали, %", 100.0)
        self.p_btn("Дублировать", self.duplicate_sel)
        self.p_btn("Удалить", self.delete_sel, "danger")

    def ai_redo_photo(self, o):
        akey = self.app.akey.get().strip()
        if not akey:
            messagebox.showerror("Редактор", "Вставьте ключ Anthropic в окне «Ключи API».")
            return
        g, st = self.seg_window()
        s = self.scene_of(g) if g else None
        narr = plain_text(s["narration"], migrate_cast(self.proj)) if s else ""
        self.say("Claude изучает фото…", WARN)

        def done(res, err):
            if err:
                self.say("ИИ не ответил", BAD)
                return
            self.snap()
            o["title"], o["labels"] = res["title"], res["labels"]
            self.after_edit(props=True)
            self.say("Готово", GOOD)
        self.run_async(lambda: ai_photo_infographic(akey, o["path"], narr,
                                                    str(self.proj.get("lang") or "English")), done)

    # ------------------------------------------------------------ экспорт
    def export_dialog(self):
        if not self.stt or not self.stt["segs"]:
            messagebox.showinfo("Экспорт", "Сначала откройте проект.")
            return
        if self.playing:
            self.stop()
        dlg = tk.Toplevel(self.app)
        dlg.title("Экспорт ролика")
        dlg.configure(bg=CARD)
        dlg.transient(self.app)
        dlg.geometry(f"+{self.app.winfo_rootx() + px(260)}+{self.app.winfo_rooty() + px(80)}")
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(26), pady=px(22))
        lbl(box, "Экспорт в высоком качестве", FN.h2).pack(anchor="w")
        lbl(box, "Кадры, обрезки, скорость, наложения и музыка соберутся в один файл.",
            FN.small, MUTED).pack(anchor="w", pady=(px(2), px(10)))
        qv = tk.StringVar(value=list(EXPORT_QUALITY)[0])
        sv = tk.StringVar(value="Как в проекте")
        fv = tk.StringVar(value="30")
        cv = tk.StringVar(value="MP4 (H.264): для YouTube")
        codecs = {"MP4 (H.264): для YouTube": "h264", "MOV (ProRes): для CapCut/Premiere": "prores"}
        for title, var, vals in (("Качество", qv, list(EXPORT_QUALITY)),
                                 ("Размер кадра", sv, list(EXPORT_SIZES)),
                                 ("Частота кадров", fv, ["24", "30", "60"]),
                                 ("Формат", cv, list(codecs))):
            lbl(box, title, FN.small, MUTED).pack(anchor="w", pady=(px(6), px(3)))
            ttk.Combobox(box, values=vals, textvariable=var, state="readonly", width=34,
                         style="Dark.TCombobox", font=FN.base).pack(anchor="w")
        mv = tk.BooleanVar(value=bool(self.stt.get("music")))
        lv = tk.BooleanVar(value=True)
        for var, t, sub in ((mv, "Добавить музыку", "Если она выбрана слева"),
                            (lv, "Выровнять громкость", "Стандарт YouTube: −14 LUFS")):
            r = tk.Frame(box, bg=CARD)
            r.pack(fill="x", pady=px(6))
            tx = tk.Frame(r, bg=CARD)
            tx.pack(side="left")
            lbl(tx, t, FN.bold).pack(anchor="w")
            lbl(tx, sub, FN.small, MUTED).pack(anchor="w")
            Toggle(r, var).pack(side="right", padx=(px(30), 0))
        lbl(box, "Максимум, 4K и 60 кадров/с кодируются долго: на слабом компьютере в несколько раз "
                 "дольше самого ролика. Для обычного YouTube хватает «Высокое» + Full HD. "
                 "Размер кадра больше, чем у картинок, не добавит деталей в сами картинки, но "
                 "текст и наложения станут чётче.", FN.tiny, DIM, wraplength=px(380),
            justify="left").pack(anchor="w", pady=(px(6), 0))
        res = {}

        def go():
            opts = {"quality": qv.get(), "short": EXPORT_SIZES[sv.get()], "fps": int(fv.get()),
                    "codec": codecs[cv.get()], "music": bool(mv.get()), "loudnorm": bool(lv.get())}
            dlg.destroy()
            self.start_export(opts)
        bt = tk.Frame(box, bg=CARD)
        bt.pack(fill="x", pady=(px(14), 0))
        RBtn(bt, "Отмена", dlg.destroy, variant="ghost", height=38, pad=18).pack(side="left")
        RBtn(bt, "Экспортировать", go, variant="primary", height=40, pad=24).pack(side="right")

    def start_export(self, opts):
        app, folder, proj = self.app, self.folder, self.proj
        self.save_now()
        missing = [s for s in proj["scenes"] if not studio_clip(folder, s["id"]).exists()]
        pre = None
        if missing:
            if not messagebox.askyesno(
                    "Экспорт", f"У {len(missing)} сцен нет готового клипа. Собрать их сейчас "
                               "по настройкам вкладки «Выпуск» (голос, субтитры, эффекты) и "
                               "потом экспортировать?"):
                return
            try:
                app.apply_fields()
            except Exception:
                pass
            st, voice, okey = app.current_settings(), app.voice_value(), app.okey.get().strip()
            pre = (st, voice, okey)
        log = app.log

        def work():
            if pre:
                render(folder, proj, pre[1], pre[0], log, pre[2])
            return studio_export(folder, proj, opts, log=log)

        def done(f):
            self.prep_sig = None
            self.say("Экспорт готов", GOOD)
            if messagebox.askyesno("Экспорт", f"Готово:\n{f}\n\nОткрыть папку?"):
                open_path(Path(f).parent)
        self.say("Идёт экспорт… ход виден в журнале", WARN)
        app.bg(work, done, self.exp_btn)


# ================================================================ приложение
class App(tk.Tk):
    def __init__(self, splash=True):
        super().__init__()
        global SC
        SC = max(1.0, min(self.winfo_fpixels("1i") / 96.0, 3.0))
        if splash:
            self.withdraw()
        init_fonts(self)
        self.title("NBS SOFT  ·  StoryVideo AI")
        self.configure(bg=BG)
        try:
            ic = brand_image("emblem.png", 64)
            if ic:
                self.iconphoto(True, ic)
        except Exception:
            pass
        sh = self.winfo_screenheight()
        self.geometry(f"{px(1280)}x{min(px(860), sh - px(90))}")
        self.minsize(px(1120), px(640))
        self.q = queue.Queue()
        self.folder = self.proj = self.cur = self._photo = None
        self.busy = 0
        self.pw = 440 if sh / SC >= 1000 else 340 if sh / SC >= 900 else 300
        self.ph = self.pw * 9 // 16

        self.subs = tk.BooleanVar(value=True)
        self.fade = tk.BooleanVar(value=True)
        self.music = tk.StringVar(value="")
        self.vol = tk.IntVar(value=15)
        self.n_var = tk.IntVar(value=20)
        self.effect_var = tk.StringVar(value="zoom in")
        self.dur_var = tk.DoubleVar(value=0.0)
        self.lang_var = tk.StringVar(value="Английский (США)")
        self.style_var = tk.StringVar(value="Кино")
        self.fmt_var = tk.StringVar(value="16:9")
        self.sub_style_var = tk.StringVar(value="Шортс: по словам")
        self.sub_color_var = tk.StringVar(value="Жёлтый")
        self.sub_font_var = tk.StringVar(value="Arial")
        self.tone = ""
        self.tpl_name = ""
        self.pace_var = tk.StringVar(value="calm")
        self.ai_q = tk.StringVar(value="Эконом (~$0.15 за сцену)")
        self.look_var = tk.StringVar(value="Без обработки")
        self.grain = tk.BooleanVar(value=False)
        self.vignette = tk.BooleanVar(value=False)
        self.sfx_on = tk.BooleanVar(value=True)
        self.punch = tk.BooleanVar(value=False)
        self.duck = tk.BooleanVar(value=True)
        self.trans_var = tk.StringVar(value="Жёсткая склейка")
        self.sfx_vol = tk.IntVar(value=30)
        self.mood_var = tk.StringVar(value="Тайна")
        self.char_on = tk.BooleanVar(value=True)
        self.hero_i = 0
        self._char_photo = None
        self._loading = False

        try:
            Motion.ON = bool(app_settings().get("animations", True))
        except Exception:
            Motion.ON = True
        self.init_styles()
        self.init_bindings()
        self.after(800, self._pulse)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(2, weight=1)
        self.build_header()
        self.bar = BusyBar(self)
        self.bar.grid(row=1, column=1, sticky="ew")
        self.body = tk.Frame(self, bg=BG)
        self.body.grid(row=2, column=1, sticky="nsew")
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=1)
        self.pages = {}
        for name in ("niche", "create", "character", "editor", "studio", "publish", "music", "shorts", "info", "chars", "upload", "channel", "schedule", "premium", "animals", "balls3d", "games3d", "toon", "studio_p", "infop", "aiw", "trend"):
            f = tk.Frame(self.body, bg=BG)
            f.place(x=0, y=0, relwidth=1, relheight=1)
            self.pages[name] = f
        self.build_create(self.pages["create"])
        self.build_character(self.pages["character"])
        self.build_editor(self.pages["editor"])
        self.studio = Studio(self.pages["studio"], self)
        self.studio.pack(fill="both", expand=True)
        self.build_publish(self.pages["publish"])
        self.build_niche(self.pages["niche"])
        self.build_music_page(self.pages["music"])
        self.build_shorts_page(self.pages["shorts"])
        self.build_info_page(self.pages["info"])
        self.build_chars_page(self.pages["chars"])
        self.build_upload_page(self.pages["upload"])
        self.build_channel_page(self.pages["channel"])
        self.build_schedule_page(self.pages["schedule"])
        try:
            import tabs_animals_p
            tabs_animals_p.build(self, self.pages["animals"], globals())
        except Exception as _ex:
            import traceback
            traceback.print_exc()
        try:
            import tabs_balls3d
            tabs_balls3d.build(self, self.pages["balls3d"], globals())
        except Exception as _ex:
            import traceback
            traceback.print_exc()
        try:
            import tabs_games3d
            tabs_games3d.build(self, self.pages["games3d"], globals())
        except Exception as e:
            print("tabs_games3d:", e)
        try:
            import tabs_toon
            tabs_toon.build(self, self.pages["toon"], globals())
        except Exception as _ex:
            import traceback
            traceback.print_exc()
        for _mod, _pg in (("studio_p", "studio_p"), ("info_p", "infop"), ("ai_writer", "aiw"), ("tabs_trend", "trend")):
            try:
                _m = __import__(_mod)
                _m.build(self, self.pages[_pg], globals())
            except Exception as _ex:
                import traceback
                traceback.print_exc()
        if PREMIUM:
            self.build_premium(self.pages["premium"])
        self.build_activity()
        self.subs.trace_add("write", lambda *a: self.proj and self.show_preview())
        self.n_var.trace_add("write", lambda *a: self.update_estimate())
        self.pace_var.trace_add("write", lambda *a: self.update_estimate())
        self.update_estimate()
        self.refresh_license()
        self._tick = 0
        self.startup_niche()
        self.write_log("Готов к работе. Вставьте ключи API, опишите историю "
                       "и нажмите «Создать сцены».")
        self.after(200, self.poll)
        self.after(2500, self._ffmpeg_check)
        self.sched_running = False
        self.after(8000, self.sched_tick)
        self.after(12000, self.kk_autotranslate)
        self.after(90000, self.kk_autotranslate)
        if splash:
            try:
                self.show_splash()
            except Exception:
                self.deiconify()
                if PREMIUM:
                    self.after(300, self.premium_start)
        elif PREMIUM:
            self.after(300, self.premium_start)

    def _ffmpeg_check(self):
        """Проверка FFmpeg — только в фоне: запуск ffmpeg может идти секунды (антивирус), окно не должно висеть."""
        if _FFCHK.get("on"):
            return
        _FFCHK["on"] = True
        box = []

        def work():
            try:
                import ffmpeg_fix as FX
                FX.ensure_path(OUT_ROOT)
                if FX.have() and FX.works() is not False:
                    box.append("ok")
                    return
                box.append("dl")
                ok = FX.download(OUT_ROOT, lambda m: None, force=FX.have())
                FX.ensure_path(OUT_ROOT)
                box.append("ready" if ok else "fail")
            except Exception:
                box.append("ok")
        threading.Thread(target=work, daemon=True).start()
        shown = set()

        def poll():
            for m in list(box):
                if m in shown:
                    continue
                shown.add(m)
                if m == "dl":
                    self.write_log("FFmpeg не найден или не запускается на этой Windows: скачиваю совместимую версию (один раз, ~100 МБ)…")
                elif m == "ready":
                    self.write_log("FFmpeg готов.")
                elif m == "fail":
                    self.write_log("FFmpeg скачать не удалось. Установите вручную: winget install Gyan.FFmpeg")
            if not ({"ok", "ready", "fail"} & set(box)):
                self.after(1500, poll)
        self.after(1500, poll)

    # ---- заставка
    def show_splash(self):
        img = brand_image("logo.png", px(480))
        if img is None:
            self.deiconify()
            return
        bgc = "#0A0A0B"
        sp = tk.Toplevel(self)
        sp.overrideredirect(True)
        sp.configure(bg=bgc)
        tk.Label(sp, image=img, bg=bgc, bd=0).pack(padx=px(80), pady=(px(34), px(6)))
        tk.Label(sp, text="StoryVideo AI", font=FN.brand, fg=ACCENT, bg=bgc).pack()
        tk.Label(sp, text="студия историй для YouTube", font=FN.small, fg=DIM,
                 bg=bgc).pack(pady=(px(2), px(16)))
        bar_w = px(240)
        sbar = tk.Canvas(sp, width=bar_w, height=px(3), bg="#1F1F24", highlightthickness=0, bd=0)
        sbar.pack(pady=(0, px(26)))

        def _sb(k):
            sbar.delete("all")
            sbar.create_rectangle(0, 0, int(bar_w * k), px(3), fill=ACCENT, outline="")
        Motion.run("splash_bar", 1500, _sb, ease=ease_io)
        sp.update_idletasks()
        w, h = sp.winfo_reqwidth(), sp.winfo_reqheight()
        sp.geometry(f"{w}x{h}+{(sp.winfo_screenwidth() - w) // 2}+"
                    f"{(sp.winfo_screenheight() - h) // 2}")
        try:
            sp.attributes("-topmost", True)
            sp.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        self._splash = sp
        self._splash_step(0.0, 1)

    def _splash_step(self, a, direction):
        sp = self._splash
        try:
            sp.attributes("-alpha", max(0.0, min(a, 1.0)))
        except tk.TclError:
            pass
        if direction == 1:
            if a < 1.0:
                self.after(30, lambda: self._splash_step(a + 0.12, 1))
            else:
                self.after(1100, lambda: self._splash_step(1.0, -1))
        else:
            if a > 0.0:
                self.after(30, lambda: self._splash_step(a - 0.12, -1))
            else:
                sp.destroy()
                try:
                    self.attributes("-alpha", 0.0)
                except tk.TclError:
                    pass
                self.deiconify()
                self.lift()

                def _win(k):
                    self.attributes("-alpha", k)
                Motion.run("win_in", 420, _win, done=lambda: self.attributes("-alpha", 1.0))
                if PREMIUM:
                    self.after(300, self.premium_start)

    # ---- стили и горячие клавиши
    def init_styles(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("Dark.TCombobox", fieldbackground=FIELD, background=FIELD, foreground=TEXT,
                    bordercolor=BORDER, lightcolor=FIELD, darkcolor=FIELD, arrowcolor=MUTED,
                    arrowsize=px(15), padding=px(8), selectbackground=FIELD,
                    selectforeground=TEXT)
        s.map("Dark.TCombobox",
              fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)],
              bordercolor=[("focus", ACCENT)], arrowcolor=[("hover", ACCENT)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)])
        self.option_add("*TCombobox*Listbox.background", FIELD)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", ON_ACCENT)
        self.option_add("*TCombobox*Listbox.font", FN.base)
        s.layout("Dark.Vertical.TScrollbar",
                 [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
                     ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        s.configure("Dark.Vertical.TScrollbar", background="#34343B", troughcolor=CARD,
                    bordercolor=CARD, lightcolor="#34343B", darkcolor="#34343B", relief="flat",
                    width=px(8))
        s.map("Dark.Vertical.TScrollbar", background=[("active", ACCENT_D)])
        try:
            s.configure("TCombobox", fieldbackground=FIELD, background=FIELD, foreground=TEXT,
                        bordercolor=BORDER, lightcolor=FIELD, darkcolor=FIELD, arrowcolor=MUTED,
                        arrowsize=px(15), padding=px(6), selectbackground=FIELD, selectforeground=TEXT,
                        insertcolor=TEXT)
            s.map("TCombobox", fieldbackground=[("readonly", FIELD), ("disabled", CARD)],
                  foreground=[("readonly", TEXT), ("disabled", DIM)],
                  bordercolor=[("focus", ACCENT), ("hover", "#4A4A52")], arrowcolor=[("hover", ACCENT)],
                  background=[("active", FIELD), ("pressed", FIELD)],
                  selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)])
            s.map("Dark.TCombobox", bordercolor=[("focus", ACCENT), ("hover", "#4A4A52")])
            s.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=TEXT,
                        bordercolor=BORDER, lightcolor=FIELD, darkcolor=FIELD, borderwidth=0,
                        rowheight=px(26), font=FN.small)
            s.map("Treeview", background=[("selected", ACCENT_BG)], foreground=[("selected", GOLD_TXT)])
            s.configure("Treeview.Heading", background="#232328", foreground=MUTED, bordercolor=BORDER,
                        lightcolor="#232328", darkcolor="#232328", relief="flat", font=FN.small_b,
                        padding=(px(8), px(5)))
            s.map("Treeview.Heading", background=[("active", "#2A2A31")], foreground=[("active", TEXT)])
            for o_ in ("Vertical", "Horizontal"):
                s.layout("%s.TScrollbar" % o_, [("%s.Scrollbar.trough" % o_, {
                    "sticky": "ns" if o_ == "Vertical" else "we",
                    "children": [("%s.Scrollbar.thumb" % o_, {"expand": "1", "sticky": "nswe"})]})])
                s.configure("%s.TScrollbar" % o_, background="#34343B", troughcolor=CARD, bordercolor=CARD,
                            lightcolor="#34343B", darkcolor="#34343B", relief="flat", width=px(8),
                            arrowsize=px(8))
                s.map("%s.TScrollbar" % o_, background=[("pressed", ACCENT), ("active", ACCENT_D)])
            s.configure("Horizontal.TScale", background=ACCENT, troughcolor=FIELD, bordercolor=BORDER,
                        lightcolor=ACCENT, darkcolor=ACCENT_D, sliderlength=px(16))
            s.map("Horizontal.TScale", background=[("active", ACCENT_H)])
            s.configure("TEntry", fieldbackground=FIELD, foreground=TEXT, bordercolor=BORDER,
                        lightcolor=FIELD, darkcolor=FIELD, insertcolor=TEXT)
            s.map("TEntry", bordercolor=[("focus", ACCENT)])
            s.configure("TSpinbox", fieldbackground=FIELD, foreground=TEXT, background=FIELD,
                        bordercolor=BORDER, lightcolor=FIELD, darkcolor=FIELD, arrowcolor=MUTED,
                        insertcolor=TEXT)
            s.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=FIELD, bordercolor=FIELD,
                        lightcolor=ACCENT_H, darkcolor=ACCENT_D)
            s.configure("TNotebook", background=BG, bordercolor=BORDER)
            s.configure("TNotebook.Tab", background=FIELD, foreground=MUTED, bordercolor=BORDER,
                        padding=(px(12), px(6)))
            s.map("TNotebook.Tab", background=[("selected", ACCENT_BG)], foreground=[("selected", GOLD_TXT)])
        except tk.TclError:
            pass
        for k_, v_ in (("*Listbox.background", FIELD), ("*Listbox.foreground", TEXT),
                       ("*Listbox.selectBackground", ACCENT_BG), ("*Listbox.selectForeground", GOLD_TXT),
                       ("*Listbox.highlightThickness", 0), ("*Listbox.relief", "flat"),
                       ("*Listbox.borderWidth", 0), ("*Listbox.activeStyle", "none"),
                       ("*Entry.insertBackground", ACCENT), ("*Text.insertBackground", ACCENT),
                       ("*Menu.background", CARD), ("*Menu.foreground", TEXT),
                       ("*Menu.activeBackground", ACCENT_BG), ("*Menu.activeForeground", GOLD_TXT),
                       ("*Menu.relief", "flat"), ("*Menu.borderWidth", 0),
                       ("*Scrollbar.background", "#34343B"), ("*Scrollbar.troughColor", CARD),
                       ("*Scrollbar.activeBackground", ACCENT_D), ("*Scrollbar.relief", "flat"),
                       ("*Scrollbar.borderWidth", 0), ("*Scrollbar.highlightThickness", 0)):
            self.option_add(k_, v_)

    def toggle_ui_lang(self):
        now = app_settings().get("ui_lang", "ru")
        new = "ru" if now == "kk" else "kk"
        save_app_settings(ui_lang=new)
        if new == "kk":
            msg = ("Интерфейс будет казахским после перезапуска программы.\n\nҚазақша интерфейс бағдарламаны қайта іске қосқаннан кейін қосылады.\n\n"
                   "Если для какого-то текста нет готового перевода, программа переведёт его через Claude (нужен ключ Anthropic) и запомнит.")
        else:
            msg = "Интерфейс станет русским после перезапуска программы."
        messagebox.showinfo("Тіл / Язык", msg)

    def kk_autotranslate(self):
        """Қазақша режимде: сөздікте жоқ жолдарды Claude арқылы фонда аудару (келесі іске қосуда көрінеді)."""
        try:
            import lang_kk
            if app_settings().get("ui_lang") != "kk":
                return
            ak = self.akey.get().strip()
            if not ak or not lang_kk.missing():
                return
            lang_kk.translate_missing_async(lambda p: claude_text(ak, "You are a precise UI translator.", p, 4000, "перевод интерфейса"))
        except Exception:
            pass

    def toggle_fullscreen(self, event=None, value=None):
        """Полный экран: F11 или кнопка в шапке, выход по Esc."""
        cur = bool(getattr(self, "_fs", False))
        new = (not cur) if value is None else bool(value)
        if new:
            self._fs_geo = self.geometry()
        try:
            self.attributes("-fullscreen", new)
            self.update_idletasks()
            ok = bool(int(self.attributes("-fullscreen"))) == new
        except tk.TclError:
            ok = False
        if new and not ok:               # окно без менеджера окон: растягиваем сами
            self._fs_manual = True
            self.geometry("%dx%d+0+0" % (self.winfo_screenwidth(), self.winfo_screenheight()))
        elif not new and getattr(self, "_fs_manual", False):
            self._fs_manual = False
            if getattr(self, "_fs_geo", None):
                self.geometry(self._fs_geo)
        self._fs = new
        try:
            self.fs_btn.configure(text="Выйти из полного" if new else "Весь экран")
        except Exception:
            pass
        return "break"

    def init_bindings(self):
        self.bind("<F11>", self.toggle_fullscreen)
        self.bind("<Escape>", lambda e: self.toggle_fullscreen(value=False) if getattr(self, "_fs", False) else None)
        self.ctx = tk.Menu(self, tearoff=0, bg=FIELD, fg=TEXT, activebackground=ACCENT,
                           activeforeground=ON_ACCENT, bd=0, font=FN.base)
        self._ctx_w = None
        for label, ev in (("Вырезать", "<<Cut>>"), ("Копировать", "<<Copy>>"),
                          ("Вставить", "<<Paste>>")):
            self.ctx.add_command(label=label, command=lambda e=ev: self._ctx_do(e))
        self.ctx.add_separator()
        self.ctx.add_command(label="Выделить всё", command=lambda: self.select_all(self._ctx_w))
        self.bind_all("<Button-3>", self._ctx_show)
        self.bind_all("<Control-KeyPress>", self._ctrl_keys)

    def _ctx_show(self, e):
        w = e.widget
        if isinstance(w, (tk.Entry, tk.Text)):
            w.focus_set()
            self._ctx_w = w
            self.ctx.tk_popup(e.x_root, e.y_root)

    def _ctx_do(self, ev):
        if self._ctx_w is not None:
            self._ctx_w.event_generate(ev)

    @staticmethod
    def select_all(w):
        if isinstance(w, tk.Text):
            w.tag_add("sel", "1.0", "end-1c")
        elif isinstance(w, tk.Entry):
            w.select_range(0, "end")
            w.icursor("end")

    def _ctrl_keys(self, e):
        """Ctrl+A везде; копирование и вставка работают и в русской раскладке."""
        w = self.focus_get()
        if not isinstance(w, (tk.Entry, tk.Text)):
            return None
        if e.keycode == 65 and os.name == "nt" or e.keysym.lower() == "a":
            self.select_all(w)
            return "break"
        if os.name != "nt" or e.keysym.lower() in ("v", "c", "x"):
            return None
        ev = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>"}.get(e.keycode)
        if ev:
            w.event_generate(ev)
            return "break"
        return None

    # ---- шапка, страницы, журнал
    def build_header(self):
        # ---- узкая панель иконок слева
        rail = tk.Frame(self, bg=RAIL, width=px(76))
        rail.grid(row=0, column=0, rowspan=5, sticky="ns")
        rail.grid_propagate(False)
        rail.pack_propagate(False)
        tk.Frame(rail, bg=RAIL_LINE, width=1).pack(side="right", fill="y")
        top = tk.Frame(rail, bg=RAIL)
        top.pack(fill="x", pady=(px(12), px(6)))
        emb = brand_image("emblem.png", px(42))
        if emb:
            tk.Label(top, image=emb, bg=RAIL, bd=0).pack()
        else:
            lg = tk.Canvas(top, width=px(42), height=px(42), bg=RAIL, highlightthickness=0)
            lg.pack()
            rrect(lg, 1, 1, px(41), px(41), px(11), fill=ACCENT, outline="")
            lg.create_text(px(21), px(21), text="N", fill=ON_ACCENT, font=FN.h2)
        tk.Frame(rail, bg=RAIL_LINE, height=1).pack(fill="x", padx=px(14), pady=(px(4), px(6)))
        bottom = tk.Frame(rail, bg=RAIL)
        bottom.pack(side="bottom", fill="x", pady=(px(4), px(10)))
        vl = lbl(bottom, "v" + NBS_VERSION, FN.rail, DIM)
        vl.configure(bg=RAIL)
        vl.pack()
        # кнопки прокручиваются колёсиком, если экран невысокий
        cv = tk.Canvas(rail, bg=RAIL, highlightthickness=0, bd=0, width=px(75))
        cv.pack(fill="both", expand=True)
        nav = tk.Frame(cv, bg=RAIL)
        win = cv.create_window(0, 0, window=nav, anchor="nw")
        nav.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))

        def _wheel(e):
            if nav.winfo_reqheight() > cv.winfo_height():
                smooth_scroll(cv, -1 if (getattr(e, "delta", 0) > 0 or getattr(e, "num", 0) == 4) else 1)

        def _bind_wheel(w_):
            w_.bind("<Enter>", lambda e: (cv.bind_all("<MouseWheel>", _wheel), cv.bind_all("<Button-4>", _wheel),
                                          cv.bind_all("<Button-5>", _wheel)), add="+")
            w_.bind("<Leave>", lambda e: (cv.unbind_all("<MouseWheel>"), cv.unbind_all("<Button-4>"),
                                          cv.unbind_all("<Button-5>")), add="+")
        _bind_wheel(cv)
        self.rail_nav, self.rail_cv, self._rail_seps = nav, cv, []

        # ---- шапка: бренд, название открытой страницы, кнопки
        h = tk.Frame(self, bg=SURFACE)
        h.grid(row=0, column=1, sticky="ew")
        tk.Frame(h, bg=RAIL_LINE, height=1).pack(side="bottom", fill="x")
        inner = tk.Frame(h, bg=SURFACE)
        inner.pack(fill="x", padx=(px(22), px(20)), pady=px(10))
        tb = tk.Frame(inner, bg=SURFACE)
        tb.pack(side="left")
        bl = tk.Label(tb, text="NBS", font=FN.brand, fg=TEXT, bg=SURFACE, bd=0)
        bl.pack(side="left")
        tk.Label(tb, text=" PREMIUM" if PREMIUM else " SOFT", font=FN.brand, fg=ACCENT, bg=SURFACE, bd=0).pack(side="left")
        tk.Frame(inner, bg=BORDER, width=1, height=px(26)).pack(side="left", padx=px(18))
        pt = tk.Frame(inner, bg=SURFACE)
        pt.pack(side="left", fill="y")
        self.page_title = tk.Label(pt, text="", font=FN.page, fg=TEXT, bg=SURFACE, bd=0)
        self.page_title.pack(side="top", anchor="w")
        self.page_line = tk.Frame(pt, bg=ACCENT, height=px(2), width=px(40))
        self.page_line.pack(side="top", anchor="w", pady=(px(4), 0))
        self.status = lbl(inner, "●  Готово", FN.bold, GOOD)
        self.status.configure(bg=SURFACE)
        self.status.pack(side="right")
        self.lic_btn = RBtn(inner, "", self.show_license, variant="ghost", height=30, pad=12,
                            font=FN.small_b)
        if LICENSE_REQUIRED:
            self.lic_btn.pack(side="right", padx=(0, px(16)))
        self.fs_btn = RBtn(inner, "Весь экран", self.toggle_fullscreen, variant="secondary", height=32, pad=14,
                           font=FN.small_b)
        self.fs_btn.pack(side="right", padx=(0, px(16)))
        Tip(self.fs_btn, "Полноэкранный режим (клавиша F11, выход: Esc)")
        self.keys_btn = RBtn(inner, "Ключи API", self.show_settings, variant="primary", height=32,
                             pad=16, font=FN.small_b)
        self.keys_btn.pack(side="right", padx=(0, px(8)))
        self.lang_btn = RBtn(inner, "Русский" if app_settings().get("ui_lang") == "kk" else "Қазақша", self.toggle_ui_lang,
                             variant="secondary", height=32, pad=14, font=FN.small_b)
        self.lang_btn.pack(side="right", padx=(0, px(8)))
        Tip(self.lang_btn, "Тіл / Язык интерфейса: Қазақша ↔ Русский (после смены нужен перезапуск)")
        self.spent_lbl = lbl(inner, "", FN.small, MUTED)
        self.spent_lbl.configure(bg=SURFACE)
        self.spent_lbl.pack(side="right", padx=(px(2), px(14)))
        Tip(self.spent_lbl, "Потрачено за месяц на API (оценка)")

        # ---- пункты (те же страницы, что в v6.3): короткая подпись под иконкой, полное имя во всплывашке
        items = [("aiw", "AI", "AI-сценарист"), ("trend", "Тренды", "Тренд ниши"), ("premium", "Премиум", "Премиум"), ("animals", "Животные", "Мир животных"), ("balls3d", "Шарики", "3D Шарики"), ("games3d", "Игры", "3D Игры"), ("toon", "Мульт", "Мультики без расхода"),
                 ("studio_p", "Студия", "Студия"), ("infop", "Инфо+", "Инфо премиум"),
                 ("create", "Создать", "1. Создание"), ("character", "Персонаж", "2. Персонаж"),
                 ("editor", "Монтаж", "3. Монтаж"), ("studio", "Редактор", "4. Редактор"),
                 ("publish", "Выпуск", "5. Выпуск"), ("shorts", "Shorts", "6. Shorts"),
                 ("info", "Инфо", "Инфо"), ("chars", "Герои", "Персонажи"), ("upload", "Загрузка", "Загрузка"),
                 ("channel", "Канал", "Канал"), ("schedule", "План", "План"), ("music", "Музыка", "Музыка"),
                 ("niche", "Ниша", "Сменить нишу")]
        self.nav, self.nav_names = {}, {}
        for k, short, full in items:
            if k == "premium" and not PREMIUM:
                continue
            b = RailBtn(nav, short, lambda k=k: self.show_page(k), key=k, tip=full)
            _bind_wheel(b)
            self.nav[k] = b
            self.nav_names[k] = full.split(". ", 1)[-1]
        self.nav_names["niche"] = "Выбор ниши"
        self.rail_ind = tk.Frame(nav, bg=ACCENT, width=px(3), height=px(28))
        self._rail_y = None
        self.nav_order = {"stories": ["aiw", "trend"] + (["premium"] if PREMIUM else []) + ["animals", "balls3d", "games3d", "toon", "studio_p", "infop", "create", "character", "editor", "studio", "publish", "shorts", "info", "chars", "upload", "channel",
                                      "schedule"],
                          "music": ["aiw", "music"], None: []}

    def startup_niche(self):
        cfg = app_settings()
        if PREMIUM and not (cfg.get("remember") and cfg.get("niche") == "music"):
            self.choose_niche("own", remember=False, save=False)
        elif cfg.get("remember") and cfg.get("niche") in ("stories", "music"):
            self.choose_niche(cfg["niche"], remember=True, save=False)
        else:
            self.set_niche(None)
            self.show_page("niche")

    def set_niche(self, niche):
        self.niche = niche
        for b in self.nav.values():
            b.pack_forget()
        for w_ in getattr(self, "_rail_seps", []):
            w_.destroy()
        self._rail_seps = []
        for k in self.nav_order.get(niche, []):
            if k in ("create", "shorts"):
                sp_ = tk.Frame(self.rail_nav, bg=RAIL_LINE, height=1)
                sp_.pack(fill="x", padx=px(16), pady=px(5))
                self._rail_seps.append(sp_)
            self.nav[k].pack(side="top", padx=(px(5), px(6)), pady=(0, px(2)))
        if niche:
            sp_ = tk.Frame(self.rail_nav, bg=RAIL_LINE, height=1)
            sp_.pack(fill="x", padx=px(16), pady=px(5))
            self._rail_seps.append(sp_)
            self.nav["niche"].pack(side="top", padx=(px(5), px(6)), pady=(0, px(8)))
        self._rail_y = None
        self.after_idle(lambda: self._rail_move(getattr(self, "_page", None), instant=True))
        self.title("NBS SOFT" + ("  ПРЕМИУМ" if PREMIUM else "") + "  ·  " + {"stories": "StoryVideo AI", "music": "Music Studio"}.get(
            niche, "Выбор ниши"))

    def choose_niche(self, niche, remember=None, save=True):
        own = niche == "own"
        if own:
            niche = "stories"
        remember = self.remember_var.get() if remember is None else remember
        if save:
            save_app_settings(niche=niche, remember=bool(remember))
        self.remember_var.set(bool(remember))
        self.set_niche(niche)
        if niche == "music":
            self.sync_music_keys()
        self.show_page("premium" if own else "create" if niche == "stories" else "music")


    def build_niche(self, page):
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        wrap = tk.Frame(page, bg=BG)
        wrap.place(relx=0.5, rely=0.46, anchor="center")
        emb = brand_image("emblem.png", px(110))
        if emb:
            tk.Label(wrap, image=emb, bg=BG, bd=0).pack()
        lbl(wrap, "Какую нишу на YouTube делаем?", FN.h1).pack(pady=(px(8), px(2)))
        lbl(wrap, "От выбора зависит, какие инструменты откроются. Нишу можно сменить в любой момент.",
            FN.base, MUTED).pack(pady=(0, px(22)))
        row = tk.Frame(wrap, bg=BG)
        row.pack()
        self.remember_var = tk.BooleanVar(value=False)
        items = (("stories", "Истории и рассказы",
                  "Видео-рассказы с ИИ: сценарий, картинки, озвучка, живые кадры, обложки и "
                  "описание для YouTube.", "Открыть истории"),
                 ("music", "Музыка",
                  "Свои и лицензионные треки, ИИ-музыка, ремикс-эффекты (slowed, nightcore, "
                  "lo-fi), обложка и видео для YouTube.", "Открыть музыку"))
        for i, (key, title, desc, btn) in enumerate(items):
            c = card(row)
            c.grid(row=0, column=i, padx=px(10), sticky="nsew")
            ci = tk.Frame(c, bg=CARD)
            ci.pack(padx=px(28), pady=px(24))
            lbl(ci, title, FN.h2).pack(anchor="w")
            lbl(ci, desc, FN.base, MUTED, wraplength=px(300), justify="left").pack(
                anchor="w", pady=(px(8), px(20)))
            RBtn(ci, btn, lambda k=key: self.choose_niche(k), variant="primary", height=46,
                 pad=26, font=FN.bold).pack(anchor="w")
        if PREMIUM:
            c = card(row)
            c.grid(row=0, column=2, padx=px(10), sticky="nsew")
            ci = tk.Frame(c, bg=CARD)
            ci.pack(padx=px(28), pady=px(24))
            lbl(ci, "Своя ниша", FN.h2, ACCENT).pack(anchor="w")
            lbl(ci, "Напишите свою нишу, и программа подстроится: ИИ-мозг, герои, рисовка, шаблоны, серии, обложки "
                    "и путь к монетизации.", FN.base, MUTED, wraplength=px(300), justify="left").pack(anchor="w", pady=(px(8), px(20)))
            RBtn(ci, "Открыть Премиум", lambda: self.choose_niche("own"), variant="primary", height=46,
                 pad=26, font=FN.bold).pack(anchor="w")
        rm = tk.Frame(wrap, bg=BG)
        rm.pack(pady=(px(20), 0))
        Toggle(rm, self.remember_var).pack(side="left")
        lbl(rm, "  Запомнить выбор и сразу открывать эту нишу", FN.small, MUTED).pack(
            side="left")

    # ---- музыкальная ниша
    def sync_music_keys(self):
        for name in ("akey", "okey", "fkey"):
            e, m = getattr(self, name), self.m_keys[name]
            if e.get().strip() and not m.get().strip():
                m.insert(0, e.get().strip())

    def music_key(self, name):
        return (self.m_keys[name].get().strip() or getattr(self, name).get().strip())

    def build_music_page(self, page):
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        sf = ScrollFrame(page)
        sf.grid(row=0, column=0, sticky="nsew", padx=px(24), pady=(px(24), px(14)))
        body = sf.inner
        gap = px(10)
        body.columnconfigure(0, weight=1, uniform="m")
        body.columnconfigure(1, weight=1, uniform="m")
        self.m_source = tk.StringVar(value="file")
        self.m_path = tk.StringVar(value="")
        self.m_rights = tk.BooleanVar(value=False)
        self.m_genre = tk.StringVar(value="Lo-Fi / Chill")
        self.m_preset = tk.StringVar(value="Lo-Fi")
        self.m_speed = tk.DoubleVar(value=0.93)
        self.m_pitch = tk.DoubleVar(value=0.0)
        self.m_reverb = tk.BooleanVar(value=False)
        self.m_vinyl = tk.BooleanVar(value=True)
        self.m_bass = tk.IntVar(value=0)
        self.m_minutes = tk.IntVar(value=0)
        self.m_ai_len = tk.IntVar(value=120)
        self.m_lib = tk.StringVar(value=[k for k in MUSIC_LIB if MUSIC_LIB[k]][0])
        self.m_wave = tk.BooleanVar(value=True)
        self.m_vertical = tk.BooleanVar(value=False)
        self.m_cover_ai = tk.BooleanVar(value=False)
        self.m_cover_img = tk.StringVar(value="")
        self.m_result = None
        self._m_photo = None

        # колонка 1: трек и звук
        c0 = card(body)
        c0.grid(row=0, column=0, sticky="nsew", padx=(0, gap), pady=(0, px(6)))
        i0 = tk.Frame(c0, bg=CARD)
        i0.pack(fill="both", expand=True, padx=px(20), pady=px(18))
        lbl(i0, "1. Трек", FN.h2).pack(anchor="w")
        Segmented(i0, ["file", "ai", "lib"], self.m_source,
                  {"file": "Свой / лицензия", "ai": "ИИ-музыка", "lib": "Библиотека"}).pack(
            anchor="w", pady=(px(8), px(8)))
        self.m_panels = {}
        pf = tk.Frame(i0, bg=CARD)
        pf.pack(fill="x")
        self.m_panels["file"] = pa = tk.Frame(pf, bg=CARD)
        fr = tk.Frame(pa, bg=CARD)
        fr.pack(fill="x")
        RBtn(fr, "Выбрать файл…", self.pick_music_file, variant="secondary", height=36,
             pad=14).pack(side="left")
        self.m_file_lbl = lbl(fr, "файл не выбран", FN.small, DIM, wraplength=px(260),
                              justify="left")
        self.m_file_lbl.pack(side="left", padx=(px(10), 0))
        rr = tk.Frame(pa, bg=CARD)
        rr.pack(fill="x", pady=(px(10), 0))
        t = tk.Frame(rr, bg=CARD)
        t.pack(side="left", fill="x", expand=True)
        lbl(t, "У меня есть права на этот трек", FN.bold).pack(anchor="w")
        lbl(t, "Свой трек, лицензия или royalty-free. Чужие песни без разрешения нельзя: "
               "YouTube блокирует такие видео, а канал получает страйки.", FN.small, MUTED,
            wraplength=px(300), justify="left").pack(anchor="w")
        Toggle(rr, self.m_rights).pack(side="right")
        lbl(pa, "Источник и лицензия (попадут в описание)", FN.small, MUTED).pack(
            anchor="w", pady=(px(10), px(4)))
        self.m_credit = make_entry(pa)
        self.m_credit.pack(fill="x", ipady=px(6))
        RBtn(pa, "Где взять легальную музыку", self.show_legal_sources, variant="ghost",
             height=30, pad=10, font=FN.small_b).pack(anchor="w", pady=(px(8), 0))
        self.m_panels["ai"] = pb = tk.Frame(pf, bg=CARD)
        lbl(pb, "ИИ создаёт оригинальный инструментальный трек в выбранном жанре. Права "
                "на него ваши. Нужен ключ fal.ai, около $0.20 за трек.", FN.small, MUTED,
            wraplength=px(340), justify="left").pack(anchor="w")
        lr = tk.Frame(pb, bg=CARD)
        lr.pack(fill="x", pady=(px(8), 0))
        lbl(lr, "Длина трека", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        Stepper(lr, self.m_ai_len, 30, 190, 10, fmt=lambda v: f"{int(v)} с").pack(side="left")
        self.m_panels["lib"] = pc = tk.Frame(pf, bg=CARD)
        lbl(pc, "Встроенные треки программы: бесплатно, без авторских прав.", FN.small,
            MUTED).pack(anchor="w")
        ttk.Combobox(pc, values=[k for k in MUSIC_LIB if MUSIC_LIB[k]], textvariable=self.m_lib,
                     state="readonly", width=24, style="Dark.TCombobox", font=FN.base).pack(
            anchor="w", pady=(px(6), 0))
        self.m_source.trace_add("write", lambda *a: self.music_source_sync())

        tk.Frame(i0, bg=BORDER, height=1).pack(fill="x", pady=(px(14), px(10)))
        lbl(i0, "Жанр", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        gc = ttk.Combobox(i0, values=list(MUSIC_GENRES), textvariable=self.m_genre,
                          state="readonly", width=26, style="Dark.TCombobox", font=FN.base)
        gc.pack(anchor="w")
        gc.bind("<<ComboboxSelected>>", lambda e: self.music_genre_changed())

        tk.Frame(i0, bg=BORDER, height=1).pack(fill="x", pady=(px(14), px(10)))
        lbl(i0, "2. Эффекты", FN.h2).pack(anchor="w")
        ChipGrid(i0, list(MUSIC_PRESETS), self.m_preset, cols=3).pack(anchor="w",
                                                                    pady=(px(8), px(8)))
        self.m_preset.trace_add("write", lambda *a: self.music_preset_changed())
        for title, var, lo, hi, step, fmt, zero in (
                ("Скорость (меняет и тон)", self.m_speed, 0.7, 1.4, 0.05,
                 lambda v: f"{v:.2f}×", None),
                ("Сдвиг тона, полутонов", self.m_pitch, -5.0, 5.0, 0.5,
                 lambda v: f"{v:+.1f}", None),
                ("Бас", self.m_bass, 0, 12, 2, lambda v: f"+{int(v)} дБ", "нет"),
                ("Длина видео, минут (повтор трека)", self.m_minutes, 0, 120, 5,
                 lambda v: f"{int(v)} мин", "как есть")):
            r = tk.Frame(i0, bg=CARD)
            r.pack(fill="x", pady=px(3))
            lbl(r, title, FN.small, MUTED).pack(side="left")
            Stepper(r, var, lo, hi, step, fmt=fmt, zero_label=zero).pack(side="right")
        for title, var in (("Эхо (reverb)", self.m_reverb), ("Шум винила", self.m_vinyl)):
            self.toggle_row(i0, title, "", var)

        # колонка 2: выпуск
        c1 = card(body)
        c1.grid(row=0, column=1, sticky="nsew", padx=(gap, 0), pady=(0, px(6)))
        i1 = tk.Frame(c1, bg=CARD)
        i1.pack(fill="both", expand=True, padx=px(20), pady=px(18))
        lbl(i1, "3. Выпуск для YouTube", FN.h2).pack(anchor="w")
        lbl(i1, "Название трека", FN.small, MUTED).pack(anchor="w", pady=(px(10), px(4)))
        self.m_title = make_entry(i1)
        self.m_title.pack(fill="x", ipady=px(6))
        self.m_title.insert(0, "Midnight Rain")
        r2 = tk.Frame(i1, bg=CARD)
        r2.pack(fill="x", pady=(px(10), 0))
        a = tk.Frame(r2, bg=CARD)
        a.pack(side="left", fill="x", expand=True, padx=(0, px(6)))
        lbl(a, "Артист / канал", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        self.m_artist = make_entry(a)
        self.m_artist.pack(fill="x", ipady=px(6))
        b = tk.Frame(r2, bg=CARD)
        b.pack(side="left", fill="x", expand=True)
        lbl(b, "Жанр на обложке", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        self.m_gtext = make_entry(b)
        self.m_gtext.pack(fill="x", ipady=px(6))
        self.m_gtext.insert(0, "LO-FI")
        self.toggle_row(i1, "Волна звука на видео", "Анимированная полоса внизу", self.m_wave)
        self.toggle_row(i1, "Вертикально 9:16", "Для Shorts и Reels", self.m_vertical)
        self.toggle_row(i1, "Обложка ИИ", "Картинка в стиле жанра, около $0.015, ключ OpenAI",
                        self.m_cover_ai)
        cr = tk.Frame(i1, bg=CARD)
        cr.pack(fill="x", pady=(px(4), 0))
        RBtn(cr, "Свой фон обложки…", self.pick_cover_img, variant="ghost", height=30, pad=10,
             font=FN.small_b).pack(side="left")
        self.m_cover_lbl = lbl(cr, "", FN.tiny, DIM)
        self.m_cover_lbl.pack(side="left", padx=(px(8), 0))
        self.m_go = RBtn(i1, "Создать трек и видео", self.run_music, variant="primary",
                         height=48, font=FN.h3)
        self.m_go.pack(fill="x", pady=(px(14), 0))
        lbl(i1, "Ключи (нужны только для ИИ-музыки, обложки ИИ и SEO от Claude)", FN.tiny,
            DIM).pack(anchor="w", pady=(px(12), 0))
        self.m_keys = {}
        for name, title in (("fkey", "fal.ai"), ("okey", "OpenAI"), ("akey", "Anthropic")):
            self.m_keys[name] = self.m_key_row(i1, title)
        tk.Frame(i1, bg=BORDER, height=1).pack(fill="x", pady=(px(14), px(10)))
        lbl(i1, "Результат", FN.h3).pack(anchor="w")
        self.m_cv = tk.Canvas(i1, width=px(320), height=px(180), bg="#0A0A0B",
                              highlightthickness=1, highlightbackground=BORDER)
        self.m_cv.pack(anchor="w", pady=(px(8), 0))
        rb = tk.Frame(i1, bg=CARD)
        rb.pack(anchor="w", pady=(px(8), 0))
        RBtn(rb, "Открыть папку", self.open_music_folder, variant="secondary", height=32,
             pad=12, font=FN.small_b).pack(side="left")
        RBtn(rb, "Открыть видео", self.open_music_video, variant="secondary", height=32,
             pad=12, font=FN.small_b).pack(side="left", padx=(px(6), 0))
        RBtn(rb, "Копировать описание", self.copy_music_seo, variant="ghost", height=32,
             pad=10, font=FN.small_b).pack(side="left", padx=(px(6), 0))
        self.m_seo = make_text(i1, 9)
        self.m_seo.pack(fill="x", pady=(px(10), 0))
        self.music_source_sync()

    def m_key_row(self, parent, title):
        r = tk.Frame(parent, bg=CARD)
        r.pack(fill="x", pady=(px(4), 0))
        lbl(r, title, FN.small, MUTED, width=10, anchor="w").pack(side="left")
        e = make_entry(r, show="•")
        e.pack(side="left", fill="x", expand=True, ipady=px(5))
        return e

    def music_source_sync(self):
        for k, f in self.m_panels.items():
            f.pack_forget()
        self.m_panels[self.m_source.get()].pack(fill="x")

    def music_preset_changed(self):
        pr = MUSIC_PRESETS.get(self.m_preset.get())
        if not pr:
            return
        self.m_speed.set(pr["speed"])
        self.m_pitch.set(pr["pitch"])
        self.m_reverb.set(pr["reverb"])
        self.m_vinyl.set(pr["vinyl"])
        self.m_bass.set(pr["bass"])

    def music_genre_changed(self):
        g = self.m_genre.get()
        self.m_preset.set(MUSIC_GENRES[g]["preset"])
        self.m_gtext.delete(0, "end")
        self.m_gtext.insert(0, g.split("/")[0].strip().upper())

    def pick_music_file(self):
        f = filedialog.askopenfilename(filetypes=[("Аудио", "*.mp3 *.wav *.m4a *.aac *.ogg *.flac")])
        if f:
            self.m_path.set(f)
            n = os.path.basename(f)
            self.m_file_lbl.configure(text=n if len(n) < 38 else n[:35] + "…", fg=TEXT)

    def pick_cover_img(self):
        f = filedialog.askopenfilename(filetypes=[("Изображения", "*.png *.jpg *.jpeg *.webp")])
        if f:
            self.m_cover_img.set(f)
            self.m_cover_lbl.configure(text=os.path.basename(f)[:30])

    def show_legal_sources(self):
        dlg = tk.Toplevel(self)
        dlg.title("Легальная музыка")
        dlg.configure(bg=CARD)
        dlg.transient(self)
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(26), pady=px(22))
        lbl(box, "Где взять музыку, которую можно выкладывать", FN.h2).pack(anchor="w")
        lbl(box, "Читайте условия лицензии: часть треков требует указать автора в описании "
                 "(программа добавит строку из поля «Источник и лицензия»).", FN.small, MUTED,
            wraplength=px(480), justify="left").pack(anchor="w", pady=(px(4), px(12)))
        for name, url in LEGAL_SOURCES:
            RBtn(box, name, lambda u=url: webbrowser.open(u), variant="secondary", height=36,
                 pad=14).pack(anchor="w", pady=px(3))
        RBtn(box, "Закрыть", dlg.destroy, variant="ghost", height=34, pad=12).pack(
            anchor="w", pady=(px(12), 0))
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx() + px(200)}+{self.winfo_rooty() + px(100)}")

    def music_opts(self):
        return {"source": self.m_source.get(), "path": self.m_path.get(),
                "rights": bool(self.m_rights.get()), "credit": self.m_credit.get().strip(),
                "genre": self.m_genre.get(), "ai_seconds": int(self.m_ai_len.get()),
                "lib": self.m_lib.get(), "speed": float(self.m_speed.get()),
                "pitch": float(self.m_pitch.get()), "reverb": bool(self.m_reverb.get()),
                "vinyl": bool(self.m_vinyl.get()), "bass": int(self.m_bass.get()),
                "minutes": int(self.m_minutes.get()), "title": self.m_title.get().strip(),
                "artist": self.m_artist.get().strip(), "genre_text": self.m_gtext.get().strip(),
                "wave": bool(self.m_wave.get()), "vertical": bool(self.m_vertical.get()),
                "cover_ai": bool(self.m_cover_ai.get()),
                "cover_image": self.m_cover_img.get() or None, "video": True}

    def run_music(self):
        o = self.music_opts()
        if o["source"] == "file" and not o["rights"]:
            messagebox.showwarning("Права на трек", "Подтвердите, что у вас есть права на этот трек "
                                   "(свой, лицензия или royalty-free). Без этого обработка "
                                   "недоступна.")
            return
        if o["source"] == "ai" and not self.music_key("fkey"):
            messagebox.showerror("Ошибка", "Для ИИ-музыки вставьте ключ fal.ai.")
            return
        akey, okey, fkey = (self.music_key(k) for k in ("akey", "okey", "fkey"))

        def done(r):
            self.m_result = r
            self.refresh_costs()
            self.show_music_result(r)
        self.bg(lambda: build_music(o, akey, okey, fkey, self.log), done, self.m_go)

    def show_music_result(self, r):
        self.m_cv.delete("all")
        try:
            im = ImageOps.fit(Image.open(r["cover"]).convert("RGB"), (px(320), px(180)),
                              Image.Resampling.LANCZOS)
            self._m_photo = ImageTk.PhotoImage(im)
            self.m_cv.create_image(0, 0, anchor="nw", image=self._m_photo)
        except Exception:
            pass
        seo = r["seo"]
        self.m_seo.delete("1.0", "end")
        self.m_seo.insert("1.0", "НАЗВАНИЯ:\n" + "\n".join(seo["titles"]) + "\n\nОПИСАНИЕ:\n" +
                          seo["description"] + "\n\nТЕГИ:\n" + ", ".join(seo["tags"]))

    def open_music_folder(self):
        if self.m_result:
            open_path(self.m_result["folder"])

    def open_music_video(self):
        if self.m_result and self.m_result.get("video"):
            open_path(self.m_result["video"])

    def copy_music_seo(self):
        self.clipboard_clear()
        self.clipboard_append(self.m_seo.get("1.0", "end").strip())
        self.log("Описание скопировано")

    def show_page(self, name):
        prev = getattr(self, "_page", None)
        if prev == "studio" and name != "studio":
            try:
                self.studio.stop()
                self.studio.save_now()
            except Exception:
                pass
            self.logbox.configure(height=5)
        self._page = name
        self.pages[name].tkraise()
        try:
            self.refresh_voice_lists()
        except Exception:
            pass
        for k, b in self.nav.items():
            b.configure(variant="rail_on" if k == name else "rail_off")
        try:
            tt = self.nav_names.get(name, "")
            self.page_title.configure(text=tt)
            full = max(px(24), FN.page.measure(tt))

            def _tf(k):
                self.page_title.configure(fg=mix(SURFACE, TEXT, k))
                self.page_line.configure(width=max(1, int(full * k)))
            Motion.run("ptitle", 360, _tf)
        except Exception:
            pass
        self._page_anim(name, prev)
        self.after_idle(lambda: self._rail_move(name))
        if name == "chars":
            try:
                self.chars_refresh()
            except Exception as ex:
                self.write_log(f"ОШИБКА: вкладка «Персонажи»: {ex}")
        if name == "studio":
            self.logbox.configure(height=2)
            self.update_idletasks()
            self.studio.on_show()

    def _page_anim(self, name, prev):
        """Новая страница мягко въезжает снизу вверх (~0,26 с)."""
        f = self.pages[name]
        if not Motion.ON or prev is None or prev == name:
            Motion.cancel("page")
            try:
                f.place_configure(y=0)
                if getattr(self, "_pg_cover", None) is not None:
                    self._pg_cover.place_forget()
            except tk.TclError:
                pass
            return
        old = getattr(self, "_pg_last", None)
        if old is not None and old is not f:
            try:
                old.place_configure(y=0)
            except tk.TclError:
                pass
        self._pg_last = f
        off = px(24)
        cover = getattr(self, "_pg_cover", None)
        if cover is None:
            cover = self._pg_cover = tk.Frame(self.body, bg=BG, height=1)
        cover.place(x=0, y=0, relwidth=1, height=off)
        cover.lift()
        f.tkraise()

        def st(k):
            y = int(round(off * (1 - k)))
            f.place_configure(y=y)
            if y > 0:
                cover.place_configure(height=y)

        def dn():
            f.place_configure(y=0)
            cover.place_forget()
        Motion.run("page", 280, st, dn)

    def _rail_move(self, name, instant=False):
        """Золотая полоска переезжает к выбранной кнопке и на ходу чуть вытягивается."""
        ind = getattr(self, "rail_ind", None)
        b = self.nav.get(name) if name else None
        if ind is None:
            return
        try:
            if b is None or not b.winfo_ismapped():
                ind.place_forget()
                self._rail_y = None
                return
            h0 = px(28)
            y1 = b.winfo_y() + (b.winfo_height() - h0) / 2.0
        except tk.TclError:
            return
        y0 = self._rail_y
        ind.lift()
        if y0 is None or instant or not Motion.ON:
            Motion.cancel("rail_ind")
            ind.place(x=0, y=int(y1), width=px(3), height=h0)
            self._rail_y = y1
            return

        def f(k):
            y = y0 + (y1 - y0) * k
            stretch = abs(y1 - y0) * 0.35 * math.sin(math.pi * k)
            ind.place(x=0, y=int(y - stretch / 2), width=px(3), height=int(h0 + stretch))
            self._rail_y = y
        Motion.run("rail_ind", 320, f, ease=ease_io)

    def _pulse(self):
        """Пока программа работает, точка статуса мягко «дышит»."""
        try:
            if self.busy > 0:
                ph = 0.5 - 0.5 * math.cos(time.perf_counter() * 4.2)
                self.status.configure(fg=mix(getattr(self, "_st_col", ACCENT), DIM, ph * 0.75))
                self._pulsing = True
                self.after(50, self._pulse)
            else:
                if getattr(self, "_pulsing", False):
                    self.status.configure(fg=getattr(self, "_st_col", GOOD))
                    self._pulsing = False
                self.after(300, self._pulse)
        except (tk.TclError, AttributeError):
            try:
                self.after(500, self._pulse)
            except tk.TclError:
                pass

    def set_status(self, text, color):
        self._st_col = color
        self.status.configure(text=f"●  {text}", fg=color)

    def build_activity(self):
        a = card(self)
        a.grid(row=4, column=1, sticky="ew", padx=px(24), pady=(0, px(18)))
        top = tk.Frame(a, bg=CARD)
        top.pack(fill="x", padx=px(14), pady=(px(10), px(4)))
        lbl(top, "Журнал", FN.bold).pack(side="left")
        RBtn(top, "Очистить", self.clear_log, variant="ghost", height=26, pad=10,
             font=FN.small_b).pack(side="right")
        self.logbox = tk.Text(a, height=5, bg=CARD, fg=MUTED, relief="flat", bd=0,
                              highlightthickness=0, font=FN.mono, padx=px(14), pady=px(2),
                              wrap="word", state="disabled", cursor="arrow",
                              selectbackground=ACCENT, selectforeground=ON_ACCENT)
        self.logbox.pack(fill="x", pady=(0, px(10)))
        self.logbox.tag_configure("ts", foreground=DIM)
        self.logbox.tag_configure("step", foreground=TEXT)
        self.logbox.tag_configure("ok", foreground=GOOD)
        self.logbox.tag_configure("err", foreground=BAD)
        self.logbox.tag_configure("hint", foreground=WARN)

    # ---- вкладка Shorts
    # ================================================================ вкладка «Инфо-видео»
    def build_info_page(self, page):
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        sf = ScrollFrame(page)
        sf.grid(row=0, column=0, sticky="nsew", padx=px(24), pady=(px(24), px(14)))
        body = tk.Frame(sf.inner, bg=BG)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        self.info, self.info_folder, self.info_sel = None, None, None
        self._info_img, self._info_after = None, None
        self.info_lang = tk.StringVar(value="Русский")
        if self.info_lang.get() not in LANGS:
            self.info_lang.set(next(iter(LANGS)))
        self.info_n = tk.IntVar(value=14)
        self.info_part = tk.IntVar(value=1)
        self.info_parts = tk.IntVar(value=1)
        self.info_size = tk.StringVar(value=list(INFO_SIZES)[0])
        self.info_theme = tk.StringVar(value="night")
        self.info_style = tk.StringVar(value="flat")
        self.info_trans = tk.StringVar(value="push")
        self.info_capmode = tk.StringVar(value="karaoke")
        self.info_polish = tk.BooleanVar(value=True)
        self.info_mood = tk.StringVar(value="Мрачный")
        self.info_tempo = tk.IntVar(value=-4)
        self.info_music = tk.StringVar(value="")
        self.info_sounds = tk.BooleanVar(value=True)
        self.info_objsnd = tk.BooleanVar(value=True)
        self.info_srate = tk.IntVar(value=0)
        self.info_spitch = tk.IntVar(value=0)
        self.info_t = tk.DoubleVar(value=70)

        left = card(body)
        left.grid(row=0, column=0, sticky="n", padx=(0, px(14)))
        li = tk.Frame(left, bg=CARD)
        li.pack(fill="both", padx=px(20), pady=px(18))
        lbl(li, "Инфо-видео", FN.h2).pack(anchor="w")
        lbl(li, "Плоская 2D-инфографика: схемы, списки, счётчики, безликие герои и крупные "
                "подписи. Картинки не нужны: всё рисует программа, платить только за сценарий "
                "Claude. Голос Microsoft бесплатный.", FN.small, MUTED, wraplength=px(330),
            justify="left").pack(anchor="w", pady=(px(2), px(10)))
        lbl(li, "О чём видео (ситуация, герой, место)", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        self.info_topic = make_text(li, 4)
        self.info_topic.configure(width=36)
        self.info_topic.pack(fill="x")
        self.info_topic.insert("1.0", "Отключили свет во всём городе, мужчина застрял на 32 этаже "
                                      "в мороз. Правила выживания и побег по лестнице.")
        row = tk.Frame(li, bg=CARD)
        row.pack(fill="x", pady=(px(10), 0))
        c1 = tk.Frame(row, bg=CARD)
        c1.pack(side="left")
        lbl(c1, "Язык", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_lang_cb = ttk.Combobox(c1, values=list(LANGS), state="readonly", width=14,
                                         style="Dark.TCombobox", font=FN.base)
        self.info_lang_cb.set(self.info_lang.get())
        self.info_lang_cb.pack(anchor="w")
        self.info_lang_cb.bind("<<ComboboxSelected>>", lambda e: self.info_on_lang())
        c2 = tk.Frame(row, bg=CARD)
        c2.pack(side="left", padx=(px(8), 0))
        lbl(c2, "Голос диктора", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_voice_cb = ttk.Combobox(c2, values=list(voices_for(self.info_lang.get())),
                                          state="readonly", width=22, style="Dark.TCombobox",
                                          font=FN.base)
        self.info_voice_cb.current(0)
        self.info_voice_cb.pack(anchor="w")
        r2 = tk.Frame(li, bg=CARD)
        r2.pack(fill="x", pady=(px(10), 0))
        lbl(r2, "Тип голоса", FN.small, MUTED).pack(side="left")
        ttk.Combobox(r2, values=list(MOODS), textvariable=self.info_mood, state="readonly", width=16,
                     style="Dark.TCombobox", font=FN.base).pack(side="left", padx=(px(8), 0))
        r3 = tk.Frame(li, bg=CARD)
        r3.pack(fill="x", pady=(px(8), 0))
        lbl(r3, "Темп", FN.small, MUTED).pack(side="left")
        Slider(r3, self.info_tempo, -40, 40, width=170).pack(side="left", padx=px(8))
        self.info_tempo_lbl = lbl(r3, "", FN.small_b, GOLD_TXT)
        self.info_tempo_lbl.pack(side="left")
        self.info_tempo.trace_add("write", lambda *a: self.info_tempo_lbl.configure(
            text=f"{self.info_tempo.get():+d}%"))
        self.info_tempo_lbl.configure(text=f"{self.info_tempo.get():+d}%")
        r4 = tk.Frame(li, bg=CARD)
        r4.pack(fill="x", pady=(px(10), 0))
        lbl(r4, "Сцен", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        Stepper(r4, self.info_n, 6, 40).pack(side="left")
        r5 = tk.Frame(li, bg=CARD)
        r5.pack(fill="x", pady=(px(8), 0))
        lbl(r5, "Часть", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        Stepper(r5, self.info_part, 1, 12).pack(side="left")
        lbl(r5, "из", FN.small, MUTED).pack(side="left", padx=px(8))
        Stepper(r5, self.info_parts, 1, 12).pack(side="left")
        lbl(li, "Название канала для заставки", FN.small, MUTED).pack(anchor="w", pady=(px(10), px(4)))
        self.info_brand = make_entry(li)
        self.info_brand.configure(width=30)
        self.info_brand.pack(fill="x", ipady=px(5))
        self.info_brand.insert(0, "SURVIVAL PROTOCOL")
        lbl(li, "Формат", FN.small, MUTED).pack(anchor="w", pady=(px(10), px(4)))
        Segmented(li, list(INFO_SIZES), self.info_size,
                  {"9:16 · 720p (черновик)": "9:16 · 720p", "9:16 · 1080p": "9:16 · 1080p",
                   "16:9 · 1080p": "16:9"}).pack(anchor="w")
        lbl(li, "Стиль рисовки", FN.small, MUTED).pack(anchor="w", pady=(px(10), px(4)))
        self.info_style_cb = ttk.Combobox(li, values=[v["name"] for v in INFO_STYLES.values()], state="readonly",
                                          width=30, style="Dark.TCombobox", font=FN.base)
        self.info_style_cb.set(INFO_STYLES["flat"]["name"])
        self.info_style_cb.pack(anchor="w")
        self.info_style_note = lbl(li, INFO_STYLES["flat"]["note"], FN.small, DIM, wraplength=px(330), justify="left")
        self.info_style_note.pack(anchor="w", pady=(px(3), 0))
        self.info_aibg = tk.BooleanVar(value=False)
        ab_ = tk.Frame(li, bg=CARD)
        ab_.pack(anchor="w", pady=(px(6), 0))
        Toggle(ab_, self.info_aibg).pack(side="left")
        lbl(ab_, "ИИ дорисовывает фоны под сюжет (2D-мультфильм, OpenAI, платно)", FN.small, MUTED).pack(side="left", padx=px(8))
        csr = tk.Frame(li, bg=CARD)
        csr.pack(anchor="w", pady=(px(6), 0))
        lbl(csr, "Рисовка героев", FN.small, MUTED).pack(side="left")
        self.info_cs_cb = ttk.Combobox(csr, values=list(INFO_CS_LABELS), state="readonly", width=30, style="Dark.TCombobox", font=FN.small)
        self.info_cs_cb.set("Как в рисовке по умолчанию")
        self.info_cs_cb.pack(side="left", padx=(px(8), 0))
        self.info_cs_cb.bind("<<ComboboxSelected>>", lambda e: self.info_on_cs())
        RBtn(li, "Анимация по ролику (файл или ссылка)…", lambda: self.learn_anim("info"), variant="secondary",
             height=34, font=FN.small).pack(anchor="w", pady=(px(6), 0))
        self.info_style_cb.bind("<<ComboboxSelected>>", lambda e: self.info_on_style())
        self.art_box = tk.Frame(li, bg=CARD)
        lbl(self.art_box, "Рисовка для ИИ (на английском)", FN.small, MUTED).pack(anchor="w", pady=(px(8), px(3)))
        self.art_style_txt = make_text(self.art_box, 4)
        self.art_style_txt.pack(fill="x")
        self.set_text(self.art_style_txt, ART_DEFAULT_STYLE)
        lbl(self.art_box, "Главный герой (как его рисовать каждый раз)", FN.small, MUTED).pack(anchor="w", pady=(px(8), px(3)))
        self.art_hero_txt = make_text(self.art_box, 2)
        self.art_hero_txt.pack(fill="x")
        RBtn(self.art_box, "Своя рисовка по ролику (ссылка или файл)", self.info_learn, variant="secondary",
             height=36, pad=14).pack(fill="x", pady=(px(8), 0))
        RBtn(self.art_box, "Нарисовать все картинки (ИИ)", self.info_art_all, variant="secondary",
             height=36, pad=14).pack(fill="x", pady=(px(6), 0))
        RBtn(self.art_box, "Перерисовать выбранный кадр", self.info_art_one, variant="ghost",
             height=34, pad=12).pack(fill="x", pady=(px(4), 0))
        self.art_cost = lbl(self.art_box, "", FN.small, DIM, wraplength=px(330), justify="left")
        self.art_cost.pack(anchor="w", pady=(px(4), 0))
        RBtn(li, "Мои герои (сохраняются)", self.info_heroes, variant="secondary", height=36, pad=14).pack(
            anchor="w", pady=(px(8), 0))
        lbl(li, "Переход между кадрами", FN.small, MUTED).pack(anchor="w", pady=(px(10), px(4)))
        self.info_trans_cb = ttk.Combobox(li, values=list(INFO_TRANS.values()), state="readonly", width=16,
                                          style="Dark.TCombobox", font=FN.base)
        self.info_trans_cb.set(INFO_TRANS["push"])
        self.info_trans_cb.pack(anchor="w")
        self.info_trans_cb.bind("<<ComboboxSelected>>", lambda e: self.info_on_trans())
        lbl(li, "Субтитры", FN.small, MUTED).pack(anchor="w", pady=(px(10), px(4)))
        Segmented(li, ["karaoke", "block", "sub", "cine"], self.info_capmode,
                  {"karaoke": "Караоке", "block": "Блоками", "sub": "Мелкие снизу", "cine": "Кино (светятся)"}).pack(anchor="w")
        self.info_capmode.trace_add("write", lambda *a: self.info_preview())
        lbl(li, "Часы в углу: время начала и подпись (пусто = без часов)", FN.small, MUTED).pack(
            anchor="w", pady=(px(10), px(4)))
        ck_ = tk.Frame(li, bg=CARD)
        ck_.pack(anchor="w")
        self.info_clock = make_entry(ck_)
        self.info_clock.configure(width=8)
        self.info_clock.pack(side="left", ipady=px(4))
        self.info_clock_note = make_entry(ck_)
        self.info_clock_note.configure(width=20)
        self.info_clock_note.pack(side="left", padx=(px(6), 0), ipady=px(4))
        self.info_clock.bind("<KeyRelease>", lambda e: self.info_preview_later())
        self.info_clock_note.bind("<KeyRelease>", lambda e: self.info_preview_later())
        lbl(li, "Цвета (для стиля «Инфографика»)", FN.small, MUTED).pack(anchor="w", pady=(px(10), px(4)))
        Segmented(li, ["night", "ember", "ice"], self.info_theme,
                  {"night": "Ночь", "ember": "Огонь", "ice": "Лёд"}).pack(anchor="w")
        self.info_theme.trace_add("write", lambda *a: self.info_preview())
        self.info_size.trace_add("write", lambda *a: self.info_preview())
        lbl(li, "Фоновая музыка (необязательно)", FN.small, MUTED).pack(anchor="w", pady=(px(10), px(4)))
        mr = tk.Frame(li, bg=CARD)
        mr.pack(fill="x")
        RBtn(mr, "Выбрать…", self.info_pick_music, variant="ghost", height=30, pad=12,
             font=FN.small_b).pack(side="left")
        self.info_music_lbl = lbl(mr, "нет", FN.small, DIM)
        self.info_music_lbl.pack(side="left", padx=px(8))
        sr_ = tk.Frame(li, bg=CARD)
        sr_.pack(fill="x", pady=(px(10), 0))
        Toggle(sr_, self.info_sounds).pack(side="left")
        lbl(sr_, "Звуки и эффекты", FN.small, MUTED).pack(side="left", padx=px(8))
        Toggle(sr_, self.info_objsnd).pack(side="left", padx=(px(12), 0))
        lbl(sr_, "Звуки предметов", FN.small, MUTED).pack(side="left", padx=px(8))
        pr_ = tk.Frame(li, bg=CARD)
        pr_.pack(fill="x", pady=(px(8), 0))
        Toggle(pr_, self.info_polish).pack(side="left")
        lbl(pr_, "Студийная обработка голоса", FN.small, MUTED).pack(side="left", padx=px(8))
        mys = RBtn(sr_, "Мои звуки", self.info_open_sfx, variant="ghost", height=28, pad=10, font=FN.small_b)
        mys.pack(side="right")
        Tip(mys, "Папка с вашими звуками. Положите туда качественные записи с именами knock.wav, creak.mp3, "
                 "slam.wav и т.д. (имена как у эффектов), и программа возьмёт их вместо встроенных. "
                 "Фон: amb_wind.mp3, amb_rain.mp3")
        self.info_write_btn = RBtn(li, "1. Написать сценарий (Claude)", self.info_write,
                                   variant="primary", height=42, pad=18)
        self.info_write_btn.pack(fill="x", pady=(px(16), 0))
        self.info_fx_btn = RBtn(li, "ИИ: звуки и эффекты на все сцены", self.info_ai_fx, variant="secondary",
                                height=36, pad=14, font=FN.small_b)
        self.info_fx_btn.pack(fill="x", pady=(px(8), 0))
        Tip(self.info_fx_btn, "Claude читает каждую сцену и ставит стук, шаги, ветер, блэкаут, дверь и другие "
                              "эффекты точно на то слово, где они происходят")
        self.info_voice_btn = RBtn(li, "Озвучить все сцены", self.info_voice_all, variant="secondary",
                                   height=36, pad=14, font=FN.small_b)
        self.info_voice_btn.pack(fill="x", pady=(px(8), 0))
        Tip(self.info_voice_btn, "Озвучивает сразу все сцены (по 3 одновременно), чтобы проверить голоса и длину")
        self.info_build_btn = RBtn(li, "2. Собрать видео", self.info_build, variant="primary",
                                   height=42, pad=18)
        self.info_build_btn.pack(fill="x", pady=(px(8), 0))
        br = tk.Frame(li, bg=CARD)
        br.pack(fill="x", pady=(px(8), 0))
        RBtn(br, "Открыть проект…", self.info_open, variant="ghost", height=32, pad=12,
             font=FN.small_b).pack(side="left")
        RBtn(br, "Папка", self.info_open_folder, variant="ghost", height=32, pad=12,
             font=FN.small_b).pack(side="right")
        self.info_res = lbl(li, "", FN.small, GOOD, wraplength=px(330), justify="left")
        self.info_res.pack(anchor="w", pady=(px(8), 0))

        right = card(body)
        right.grid(row=0, column=1, sticky="nsew")
        ri = tk.Frame(right, bg=CARD)
        ri.pack(fill="both", expand=True, padx=px(20), pady=px(18))
        top = tk.Frame(ri, bg=CARD)
        top.pack(fill="x")
        lbl(top, "Сцены", FN.h2).pack(side="left")
        for t_, f_ in (("Удалить", self.info_del), ("Разбить все", lambda: self.info_split(True)),
                       ("Разбить по фразам", lambda: self.info_split(False)),
                       ("Вниз", lambda: self.info_move(1)),
                       ("Вверх", lambda: self.info_move(-1)), ("+ Сцена", self.info_add)):
            RBtn(top, t_, f_, variant="ghost" if t_ != "+ Сцена" else "secondary", height=30,
                 pad=10, font=FN.small_b).pack(side="right", padx=(px(4), 0))
        self.info_list = tk.Listbox(ri, height=7, bg="#1A1A1F", fg=TEXT, bd=0, highlightthickness=1,
                                    highlightbackground=BORDER, font=FN.base, selectmode="browse",
                                    activestyle="none", selectbackground=ACCENT,
                                    selectforeground=ON_ACCENT, exportselection=False)
        self.info_list.pack(fill="x", pady=(px(8), px(10)))
        self.info_list.bind("<<ListboxSelect>>", lambda e: self.info_select())
        mid = tk.Frame(ri, bg=CARD)
        mid.pack(fill="x")
        pv = tk.Frame(mid, bg=CARD)
        pv.pack(side="right", padx=(px(14), 0), anchor="n")
        self.info_canvas = tk.Label(pv, bg="#05070c", bd=0)
        self.info_canvas.pack()
        tr = tk.Frame(pv, bg=CARD)
        tr.pack(fill="x", pady=(px(6), 0))
        lbl(tr, "Время кадра", FN.small, MUTED).pack(side="left")
        Slider(tr, self.info_t, 0, 100, width=150).pack(side="right")
        self.info_t.trace_add("write", lambda *a: self.info_preview_later())
        RBtn(pv, "Послушать сцену", self.info_listen, variant="secondary", height=34, pad=14,
             font=FN.small_b).pack(fill="x", pady=(px(8), 0))
        ed = tk.Frame(mid, bg=CARD)
        ed.pack(side="left", fill="both", expand=True)
        lbl(ed, "Текст диктора (он же подпись в кадре)", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_narr = make_text(ed, 3)
        self.info_narr.pack(fill="x")
        lbl(ed, "Озвучка этой сцены (своя, если нужно)", FN.small, MUTED).pack(anchor="w", pady=(px(8), px(3)))
        rv = tk.Frame(ed, bg=CARD)
        rv.pack(fill="x")
        self.info_svoice_cb = ttk.Combobox(rv, values=["Как у диктора"] + list(voices_for(self.info_lang.get())),
                                           state="readonly", width=22, style="Dark.TCombobox", font=FN.base)
        self.info_svoice_cb.current(0)
        self.info_svoice_cb.pack(side="left")
        self.info_smood_cb = ttk.Combobox(rv, values=["Как у всех"] + list(MOODS), state="readonly", width=15,
                                          style="Dark.TCombobox", font=FN.base)
        self.info_smood_cb.current(0)
        self.info_smood_cb.pack(side="left", padx=(px(8), 0))
        rt = tk.Frame(ed, bg=CARD)
        rt.pack(fill="x", pady=(px(6), 0))
        lbl(rt, "Темп", FN.small, MUTED).pack(side="left")
        Slider(rt, self.info_srate, -40, 40, width=110).pack(side="left", padx=px(6))
        self.info_srate_lbl = lbl(rt, "+0%", FN.small_b, GOLD_TXT)
        self.info_srate_lbl.pack(side="left")
        lbl(rt, "Тон", FN.small, MUTED).pack(side="left", padx=(px(12), 0))
        Slider(rt, self.info_spitch, -30, 30, width=110).pack(side="left", padx=px(6))
        self.info_spitch_lbl = lbl(rt, "+0", FN.small_b, GOLD_TXT)
        self.info_spitch_lbl.pack(side="left")
        self.info_srate.trace_add("write", lambda *a: self.info_srate_lbl.configure(text=f"{self.info_srate.get():+d}%"))
        self.info_spitch.trace_add("write", lambda *a: self.info_spitch_lbl.configure(text=f"{self.info_spitch.get():+d}"))
        lbl(rt, "(к общему)", FN.small, DIM).pack(side="left", padx=px(6))
        for cb_ in (self.info_svoice_cb, self.info_smood_cb):
            cb_.bind("<<ComboboxSelected>>", lambda e: self.info_apply())
        r6 = tk.Frame(ed, bg=CARD)
        r6.pack(fill="x", pady=(px(8), 0))
        c3 = tk.Frame(r6, bg=CARD)
        c3.pack(side="left")
        lbl(c3, "Ярлык сверху", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_label = make_entry(c3)
        self.info_label.pack(anchor="w", ipady=px(4))
        self.info_label.configure(width=22)
        c4 = tk.Frame(r6, bg=CARD)
        c4.pack(side="left", padx=(px(8), 0))
        lbl(c4, "Золотые слова", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_hl = make_entry(c4)
        self.info_hl.pack(anchor="w", ipady=px(4))
        self.info_hl.configure(width=16)
        lbl(ed, "Что нарисовать", FN.small, MUTED).pack(anchor="w", pady=(px(8), px(3)))
        self.info_type_cb = ttk.Combobox(ed, values=list(INFO_TYPE_NAMES.values()), state="readonly",
                                         width=30, style="Dark.TCombobox", font=FN.base)
        self.info_type_cb.current(0)
        self.info_type_cb.pack(anchor="w")
        self.info_type_cb.bind("<<ComboboxSelected>>", lambda e: self.info_apply())
        r7 = tk.Frame(ed, bg=CARD)
        r7.pack(fill="x", pady=(px(8), 0))
        c5 = tk.Frame(r7, bg=CARD)
        c5.pack(side="left")
        lbl(c5, "Заголовок на схеме", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_vtitle = make_entry(c5)
        self.info_vtitle.pack(anchor="w", ipady=px(4))
        self.info_vtitle.configure(width=22)
        c6 = tk.Frame(r7, bg=CARD)
        c6.pack(side="left", padx=(px(8), 0))
        self.info_val_lbl = lbl(c6, "Значение", FN.small, MUTED)
        self.info_val_lbl.pack(anchor="w", pady=(0, px(3)))
        self.info_vvalue = make_entry(c6)
        self.info_vvalue.pack(anchor="w", ipady=px(4))
        self.info_vvalue.configure(width=16)
        self.info_items_lbl = lbl(ed, "Пункты (по одному в строке)", FN.small, MUTED)
        self.info_items_lbl.pack(anchor="w", pady=(px(8), px(3)))
        self.info_items = make_text(ed, 4)
        self.info_items.pack(fill="x")
        self.info_hint = lbl(ed, "", FN.small, DIM, wraplength=px(420), justify="left")
        self.info_hint.pack(anchor="w", pady=(px(6), 0))
        r8 = tk.Frame(ed, bg=CARD)
        r8.pack(fill="x", pady=(px(8), 0))
        c7 = tk.Frame(r8, bg=CARD)
        c7.pack(side="left")
        lbl(c7, "Как появляется", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_anim_cb = ttk.Combobox(c7, values=list(INFO_ANIMS.values()), state="readonly", width=12,
                                         style="Dark.TCombobox", font=FN.base)
        self.info_anim_cb.current(0)
        self.info_anim_cb.pack(anchor="w")
        c7b = tk.Frame(r8, bg=CARD)
        c7b.pack(side="left", padx=(px(8), 0))
        lbl(c7b, "Одежда героев (переодеть)", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_outfit_cb = ttk.Combobox(c7b, values=list(SCENE_OUTFITS), state="readonly", width=24,
                                           style="Dark.TCombobox", font=FN.base)
        self.info_outfit_cb.set("как в сценарии")
        self.info_outfit_cb.pack(anchor="w")
        r8b = tk.Frame(ed, bg=CARD)
        r8b.pack(fill="x", pady=(px(8), 0))
        for attr_, title_, tab_, w_ in (("info_pose_cb2", "Поза героев", SCENE_POSES, 18), ("info_seat_cb", "Где сидит", SCENE_SEATS, 20),
                                        ("info_pov_cb", "Первое лицо (камера глазами героя)", SCENE_POVS, 26)):
            f_ = tk.Frame(r8b, bg=CARD)
            f_.pack(side="left", padx=(0, px(8)))
            lbl(f_, title_, FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
            cb_ = ttk.Combobox(f_, values=list(tab_), state="readonly", width=w_, style="Dark.TCombobox", font=FN.base)
            cb_.set(list(tab_)[0])
            cb_.pack(anchor="w")
            cb_.bind("<<ComboboxSelected>>", lambda e: self.info_apply())
            setattr(self, attr_, cb_)
        c8 = tk.Frame(r8, bg=CARD)
        c8.pack(side="left", padx=(px(8), 0))
        lbl(c8, "Камера", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_cam_cb = ttk.Combobox(c8, values=list(INFO_CAMS.values()), state="readonly", width=14,
                                        style="Dark.TCombobox", font=FN.base)
        self.info_cam_cb.current(0)
        self.info_cam_cb.pack(anchor="w")
        cg = tk.Frame(r8, bg=CARD)
        cg.pack(side="left", padx=(px(8), 0))
        lbl(cg, "Цвет кадра", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_grade_cb = ttk.Combobox(cg, values=list(INFO_GRADES.values()), state="readonly", width=16,
                                          style="Dark.TCombobox", font=FN.base)
        self.info_grade_cb.current(0)
        self.info_grade_cb.pack(anchor="w")
        c9 = tk.Frame(r8, bg=CARD)
        c9.pack(side="left", padx=(px(8), 0))
        lbl(c9, "Фоновый звук", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_amb_cb = ttk.Combobox(c9, values=list(INFO_AMBIENCE.values()), state="readonly", width=12,
                                        style="Dark.TCombobox", font=FN.base)
        self.info_amb_cb.current(0)
        self.info_amb_cb.pack(anchor="w")
        self.info_amb_cb.bind("<<ComboboxSelected>>", lambda e: self.info_apply())
        r9 = tk.Frame(ed, bg=CARD)
        r9.pack(fill="x", pady=(px(8), 0))
        c10 = tk.Frame(r9, bg=CARD)
        c10.pack(side="left")
        lbl(c10, "Поза героя", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_pose_cb = ttk.Combobox(c10, values=["Авто"] + list(INFO_POSES.values()), state="readonly", width=12,
                                         style="Dark.TCombobox", font=FN.base)
        self.info_pose_cb.current(0)
        self.info_pose_cb.pack(anchor="w")
        self.info_pose_cb.bind("<<ComboboxSelected>>", lambda e: self.info_apply())
        c11 = tk.Frame(r9, bg=CARD)
        c11.pack(side="left", padx=(px(8), 0))
        lbl(c11, "Плашка-таймер (0:59, ДЕНЬ 3)", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.info_hud = make_entry(c11)
        self.info_hud.configure(width=20)
        self.info_hud.pack(anchor="w", ipady=px(4))
        r9b = tk.Frame(ed, bg=CARD)
        r9b.pack(fill="x", pady=(px(8), 0))
        self.info_extra = {}
        for key, title, wd in (("chips", "Плашки сверху (через запятую, «!» = красная)", 26),
                               ("progress", "Шаги (2/4)", 7), ("stamp", "Штамп", 14),
                               ("say", "Реплика героя", 20)):
            cx_ = tk.Frame(r9b, bg=CARD)
            cx_.pack(side="left", padx=(0, px(8)))
            lbl(cx_, title, FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
            en_ = make_entry(cx_)
            en_.configure(width=wd)
            en_.pack(anchor="w", ipady=px(4))
            self.info_extra[key] = en_
        lbl(ed, "Звуки и эффекты по времени (по строке: «слово 5: door_knock» или «2.5 с: blackout»)",
            FN.small, MUTED, wraplength=px(430), justify="left").pack(anchor="w", pady=(px(8), px(3)))
        self.info_fxbox = make_text(ed, 3)
        self.info_fxbox.pack(fill="x")
        lbl(ed, "Типы: " + ", ".join(INFO_EFFECTS), FN.small, DIM, wraplength=px(430),
            justify="left").pack(anchor="w", pady=(px(4), 0))
        for cb_ in (self.info_anim_cb, self.info_cam_cb, self.info_grade_cb, self.info_outfit_cb):
            cb_.bind("<<ComboboxSelected>>", lambda e: self.info_apply())
        RBtn(ed, "Применить к сцене", self.info_apply, variant="primary", height=34, pad=16,
             font=FN.small_b).pack(anchor="w", pady=(px(8), 0))
        RBtn(ed, "ИИ нарисует незнакомые предметы", self.info_draw_icons, variant="ghost", height=30,
             pad=12, font=FN.small_b).pack(anchor="w", pady=(px(6), 0))
        RBtn(ed, "Авто-режиссёр: голос, ритм, свет, камера, массовка", self.info_director, variant="primary", height=32,
             pad=14, font=FN.small_b).pack(anchor="w", pady=(px(8), 0))
        wr_ = tk.Frame(ed, bg=ed["bg"])
        wr_.pack(anchor="w", pady=(px(6), 0))
        lbl(wr_, "Мир:", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
        self.info_world_cb = ttk.Combobox(wr_, state="readonly", width=14, values=["2D (плоский)", "3D (объёмный)"])
        self.info_world_cb.pack(side="left")
        self.info_world_cb.set("3D (объёмный)" if (self.info or {}).get("world") == "3d" else "2D (плоский)")
        self.info_world_cb.bind("<<ComboboxSelected>>", lambda e: self.info_set_world())
        RBtn(wr_, "Библиотека стилей…", self.info_style_lib, variant="ghost", height=28, pad=10,
             font=FN.small_b).pack(side="left", padx=(px(10), 0))
        lbl(ed, "Промпт кадра: что должно быть на рисунке (можно по-русски)", FN.small, MUTED).pack(
            anchor="w", pady=(px(12), px(3)))
        self.info_prompt = make_text(ed, 3)
        self.info_prompt.pack(fill="x")
        self.info_prompt_btn = RBtn(ed, "ИИ: нарисовать кадр по промпту", self.info_redraw, variant="primary",
                                    height=36, pad=16, font=FN.small_b)
        self.info_prompt_btn.pack(anchor="w", pady=(px(8), 0))
        Tip(self.info_prompt_btn, "Claude перерисует схему этого кадра по вашему описанию. "
                                  "Например: «лифт застрял между этажами, красная лампа мигает, внутри человек»")
        for w_ in (self.info_label, self.info_hl, self.info_vtitle, self.info_vvalue):
            w_.bind("<Return>", lambda e: self.info_apply())
        self.info_type_hint()

    INFO_HINTS = {
        "art": ("Не нужно", "В поле «Пункты» напишите описание картинки по-английски: кто, где, что делает, ракурс, свет. Потом «Перерисовать выбранный кадр»."),
        "objects": ("Не нужно", "Пункты: слова через запятую или по одному в строке: свеча, ключ, телефон, лифт, рюкзак. Нет значка? Нажмите «ИИ нарисует незнакомые предметы»."),
        "custom": ("Не нужно", "Рисунок из фигур (JSON). Проще всего написать промпт кадра ниже и нажать «ИИ: нарисовать кадр». Здесь можно поправить вручную."),
        "building": ("Этажи", "Пункты: «32: Марк», «35: сосед стучит» (первый герой золотой). В «Значение» диапазон этажей: 21-40."),
        "plan": ("Не нужно", "Пункты: «Комната: кровать, свеча», «Кухня: коробка». До 4 комнат. Значки: вода, еда, свеча, палатка, кровать, ключ, инструмент."),
        "list": ("Не нужно", "Заголовок: СПИСОК. Пункты: строки, появляются по одной."),
        "counter": ("Число", "Значение: 38, или 0:01, или -60°. Пункт: подпись под числом. Число считает от нуля."),
        "cards": ("Не нужно", "Пункты: «+9°C | в комнате», «+13°C | в палатке» (2-3 карточки)."),
        "scene": ("Место", "Значение: door, corridor, window, stairs, city, truck, room, road. Пункты: герои (hero, старик, ребёнок, женщина, силуэт)."),
        "chart": ("Подпись точки", "Пункты: числа «10, 14, 22, 40, 61». Значение: подпись последней точки."),
        "dots": ("Сколько шагов", "Значение: число (до 40). Заголовок: что считаем (шагов, дней)."),
        "text": ("Не нужно", "Заголовок: короткая крупная фраза."),
        "outro": ("Не нужно", "Заголовок: название канала. Пункты: призыв «Хочешь узнать, что было дальше?»."),
    }

    def info_type_key(self):
        names = list(INFO_TYPE_NAMES.values())
        i = names.index(self.info_type_cb.get()) if self.info_type_cb.get() in names else 0
        return list(INFO_TYPE_NAMES)[i]

    def info_type_hint(self):
        lab, hint = self.INFO_HINTS.get(self.info_type_key(), ("", ""))
        self.info_val_lbl.configure(text="Значение: " + lab.lower() if lab != "Не нужно" else "Значение")
        self.info_hint.configure(text=hint)

    def info_on_lang(self):
        self.info_lang.set(self.info_lang_cb.get())
        vals = list(voices_for(self.info_lang.get()))
        self.info_voice_cb.configure(values=vals)
        self.info_voice_cb.current(0)
        self.info_svoice_cb.configure(values=["Как у диктора"] + vals)
        self.info_svoice_cb.current(0)

    def info_voice_value(self):
        return voices_for(self.info_lang.get()).get(self.info_voice_cb.get(), "en-US-GuyNeural")

    def info_tune(self):
        return tune_str({"mood": MOODS.get(self.info_mood.get(), ""), "rate": int(self.info_tempo.get()),
                         "pitch": 0})

    def info_pick_music(self):
        p = filedialog.askopenfilename(title="Фоновая музыка", filetypes=[("Звук", "*.mp3 *.wav *.m4a *.ogg"),
                                                                           ("Все файлы", "*.*")])
        if p:
            self.info_music.set(p)
            self.info_music_lbl.configure(text=Path(p).name[:30])

    def info_on_style(self):
        key = next((k for k, v in INFO_STYLES.items() if v["name"] == self.info_style_cb.get()), "flat")
        self.info_style.set(key)
        self.info_style_note.configure(text=INFO_STYLES[key]["note"])
        if self.info:
            self.info["style"] = key
        if key == "art":
            self.art_box.pack(anchor="w", fill="x", after=self.info_style_note)
            self.info_capmode.set("sub")
            self.info_trans.set("fade")
            self.info_trans_cb.set(INFO_TRANS["fade"])
            self.art_cost_update()
        else:
            self.art_box.pack_forget()
        self.info_preview()

    def art_cost_update(self):
        n = sum(1 for s_ in (self.info or {}).get("scenes", []) if (s_.get("visual") or {}).get("type") == "art")
        per = IMAGE_PRICES.get((IMAGE_MODEL, IMAGE_QUALITY), 0.02)
        self.art_cost.configure(text=f"Картинка стоит примерно ${per:.3f}. Кадров с картинками: {n}, "
                                     f"всего примерно ${n * per:.2f}. Ключ OpenAI нужен.")

    def art_sync(self):
        """Переносит тексты рисовки и героя в проект."""
        if self.info is None:
            return
        self.info["art"] = {"style": self.art_style_txt.get("1.0", "end").strip(),
                            "hero": self.art_hero_txt.get("1.0", "end").strip()}

    def info_art_all(self):
        if not self.info_need():
            return
        self.info_apply(refresh=False)
        okey = self.okey.get().strip()
        if not okey:
            messagebox.showinfo("Картинки", "Вставьте ключ OpenAI в окне «Ключи API».")
            self.show_settings()
            return
        self.art_sync()
        self.info_save()
        folder, proj = self.info_folder, self.info
        self.info_res.configure(text="Рисую картинки, это несколько минут…", fg=MUTED)

        def work():
            return gen_art_images(folder, proj, okey, self.log)

        def done(n):
            self.info_save()
            self.info_preview()
            self.info_res.configure(text=f"Готово: нарисовано {n} картинок.", fg=GOOD)
        self.bg(work, done)

    def info_art_one(self):
        s = self.info_cur()
        if not s or not self.info_need():
            return
        self.info_apply(refresh=False)
        if s["visual"]["type"] != "art":
            messagebox.showinfo("Картинки", "У этого кадра тип не «ИИ-картинка на весь кадр».")
            return
        okey = self.okey.get().strip()
        if not okey:
            messagebox.showinfo("Картинки", "Вставьте ключ OpenAI в окне «Ключи API».")
            self.show_settings()
            return
        self.art_sync()
        self.info_save()
        folder, proj, idx = self.info_folder, self.info, self.info_sel

        def work():
            return gen_art_images(folder, proj, okey, self.log, only=idx, force=True)

        def done(n):
            self.info_save()
            self.info_preview()
        self.bg(work, done)

    def learn_anim(self, mode="editor"):
        """Окно «Анимация по ролику»: файл или ссылка, Claude разбирает монтаж и анимации, 2D-планировщик повторяет приёмы."""
        proj = self.info if mode == "info" else self.proj
        if not proj:
            messagebox.showinfo("Анимация по ролику", "Сначала откройте или создайте проект.")
            return
        dlg = tk.Toplevel(self)
        dlg.title("Анимация по ролику")
        dlg.configure(bg=CARD)
        dlg.transient(self)
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(24), pady=px(20))
        lbl(box, "Анимация по ролику", FN.h2).pack(anchor="w")
        lbl(box, "Вставьте ссылку на ролик или выберите файл. Claude посмотрит кадры, поймёт монтаж, жесты, эмоции, инфо-панели и ритм нарезки, "
                 "и ИИ будет придумывать 2D-анимацию вашей истории в таком же духе (своими персонажами, без копирования сюжета). "
                 "Нужен только ключ Anthropic.", FN.small, MUTED, wraplength=px(520), justify="left").pack(anchor="w", pady=(px(2), px(10)))
        ent = make_entry(box)
        ent.configure(width=60)
        ent.pack(fill="x", ipady=px(5))
        cur = proj.get("ref2d") or ""
        status = lbl(box, "Сейчас: референс задан, анимации будут в его духе." if cur else "Сейчас: референса нет.", FN.small, MUTED,
                     wraplength=px(520), justify="left")

        def pick():
            f = filedialog.askopenfilename(title="Ролик", filetypes=[("Видео", "*.mp4 *.mov *.mkv *.webm *.avi"), ("Все файлы", "*.*")], parent=dlg)
            if f:
                ent.delete(0, "end")
                ent.insert(0, f)

        def reset_plans():
            for s_ in proj.get("scenes", []):
                s_.pop("spec2d_raw", None)

        def go():
            src = ent.get().strip()
            akey = self.akey.get().strip()
            if not src:
                return
            if not akey:
                messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API».", parent=dlg)
                return
            status.configure(text="Claude смотрит ролик, это 1-3 минуты…", fg=MUTED)
            tmp = OUT_ROOT / "ref_tmp"

            def work():
                return analyze_animation_reference(akey, src, tmp, self.log)

            def done(txt):
                proj["ref2d"] = txt
                reset_plans()
                if mode == "info":
                    self.info_save()
                else:
                    save_project(self.folder, proj)
                status.configure(text="Готово. Теперь нажмите 2D-мультфильм (в «Инфо» пересоберите сцены): анимации будут как в ролике.", fg=GOOD)
            self.bg(work, done)

        def clear():
            proj.pop("ref2d", None)
            reset_plans()
            status.configure(text="Референс убран.", fg=MUTED)
        row = tk.Frame(box, bg=CARD)
        row.pack(fill="x", pady=(px(10), 0))
        status.pack(anchor="w", pady=(px(8), 0))
        RBtn(row, "Файл…", pick, variant="secondary", height=36, pad=14).pack(side="left")
        RBtn(row, "Изучить анимации", go, variant="primary", height=36, pad=14).pack(side="left", padx=px(8))
        RBtn(row, "Убрать", clear, variant="ghost", height=36, pad=14).pack(side="left")
        RBtn(row, "Закрыть", dlg.destroy, variant="ghost", height=36, pad=14).pack(side="right")
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx() + px(160)}+{self.winfo_rooty() + px(100)}")

    def info_learn(self):
        """Окно «Своя рисовка по ролику»: ссылка или файл, Claude смотрит кадры и делает рисовку и сюжет."""
        dlg = tk.Toplevel(self)
        dlg.title("Своя рисовка по ролику")
        dlg.configure(bg=CARD)
        dlg.transient(self)
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(24), pady=px(20))
        lbl(box, "Своя рисовка по ролику", FN.h2).pack(anchor="w")
        lbl(box, "Вставьте ссылку на ролик (YouTube и другие) или выберите файл. Claude посмотрит кадры, опишет рисовку и героя, "
                 "подберёт камеру и субтитры и предложит похожий, но новый сюжет. Для разбора нужен только ключ Anthropic. "
                 "Картинки потом рисует ИИ (ключ OpenAI).", FN.small, MUTED, wraplength=px(520), justify="left").pack(
            anchor="w", pady=(px(2), px(10)))
        ent = make_entry(box)
        ent.configure(width=60)
        ent.pack(fill="x", ipady=px(5))

        def pick():
            f = filedialog.askopenfilename(title="Ролик", filetypes=[("Видео", "*.mp4 *.mov *.mkv *.webm *.avi"),
                                                                    ("Все файлы", "*.*")], parent=dlg)
            if f:
                ent.delete(0, "end")
                ent.insert(0, f)
        row = tk.Frame(box, bg=CARD)
        row.pack(fill="x", pady=(px(10), 0))
        status = lbl(box, "", FN.small, MUTED, wraplength=px(520), justify="left")
        status.pack(anchor="w", pady=(px(8), 0))
        akey = self.akey.get().strip()
        lang_name = LANGS.get(self.info_lang.get(), next(iter(LANGS.values())))[0]

        def go():
            src = ent.get().strip()
            if not src:
                return
            if not akey:
                messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API».", parent=dlg)
                return
            status.configure(text="Claude смотрит ролик, это 1-3 минуты…", fg=MUTED)
            tmp = OUT_ROOT / "ref_tmp"

            def work():
                return analyze_reference_video(akey, src, lang_name, tmp, self.log)

            def done(r):
                self.info_apply_reference(r)
                status.configure(text="Готово: рисовка, герой и сюжет подставлены. Закройте окно и нажмите «Написать сценарий».", fg=GOOD)
            self.bg(work, done)
        RBtn(row, "Файл…", pick, variant="secondary", height=36, pad=14).pack(side="left")
        RBtn(row, "Изучить ролик", go, variant="primary", height=36, pad=14).pack(side="left", padx=px(8))
        RBtn(row, "Закрыть", dlg.destroy, variant="ghost", height=36, pad=14).pack(side="right")
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx() + px(160)}+{self.winfo_rooty() + px(100)}")

    def info_apply_reference(self, r):
        key = "art"
        self.info_style.set(key)
        self.info_style_cb.set(INFO_STYLES[key]["name"])
        self.info_on_style()
        self.set_text(self.art_style_txt, r["style_prompt"])
        self.set_text(self.art_hero_txt, r.get("hero_prompt", ""))
        if r.get("captions") in ("sub", "karaoke", "block", "cine"):
            self.info_capmode.set(r["captions"])
        if r.get("format") == "9:16":
            self.info_size.set("9:16 · 1080p")
        else:
            self.info_size.set("16:9 · 1080p")
        topic = (r.get("plot") or r.get("topic") or "").strip()
        if topic:
            self.set_text(self.info_topic, topic)
        self.art_sync() if self.info else None
        msg = r.get("style_name") or "рисовка"
        self.info_res.configure(text=f"Рисовка «{msg}» взята из ролика. Сюжет подставлен в поле «О чём видео».", fg=GOOD)
        self.info_learned = r

    def info_on_cs(self):
        key = INFO_CS_LABELS.get(self.info_cs_cb.get(), "")
        if self.info is not None:
            self.info["charstyle"] = key
            for sc_ in self.info.get("scenes", []):
                sc_.pop("spec2d", None)
        try:
            self.chars_preview()
        except Exception:
            pass

    def info_on_trans(self):
        key = next((k for k, v in INFO_TRANS.items() if v == self.info_trans_cb.get()), "push")
        self.info_trans.set(key)
        if self.info:
            self.info["trans"] = key

    def info_save(self):
        if self.info and self.info_folder:
            self.info.update({"lang": self.info_lang.get(), "size": self.info_size.get(),
                              "theme": self.info_theme.get(), "style": self.info_style.get(), "trans": self.info_trans.get(),
                              "capmode": self.info_capmode.get(), "polish": bool(self.info_polish.get()),
                              "clock": self.info_clock.get().strip(), "clock_note": self.info_clock_note.get().strip(),
                              "voice": self.info_voice_cb.get(), "aibg": bool(self.info_aibg.get()),
                              "charstyle": INFO_CS_LABELS.get(self.info_cs_cb.get(), ""),
                              "mood": self.info_mood.get(), "tempo": int(self.info_tempo.get()),
                              "brand": self.info_brand.get().strip(), "music": self.info_music.get(),
                              "sounds": bool(self.info_sounds.get()), "objsounds": bool(self.info_objsnd.get()),
                              "mood_key": MOODS.get(self.info_mood.get(), ""),
                              "topic": self.info_topic.get("1.0", "end").strip(), "cast": self.info_cast(),
                              "art": {"style": self.art_style_txt.get("1.0", "end").strip(),
                                      "hero": self.art_hero_txt.get("1.0", "end").strip()}})
            (self.info_folder / "info.json").write_text(
                json.dumps(self.info, ensure_ascii=False, indent=2), encoding="utf-8")

    def info_need(self):
        if not self.info or not self.info.get("scenes"):
            messagebox.showinfo("Инфо-видео", "Сначала нажмите «Написать сценарий» или откройте проект.")
            return False
        return True

    def info_write(self):
        akey = self.akey.get().strip()
        if not akey:
            messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API» (кнопка вверху).")
            self.show_settings()
            return
        topic = self.info_topic.get("1.0", "end").strip()
        if not topic:
            messagebox.showinfo("Инфо-видео", "Опишите, о чём видео.")
            return
        if self.info and self.info.get("scenes") and not messagebox.askyesno(
                "Новый сценарий", "Текущие сцены будут заменены. Продолжить?"):
            return
        n, part, parts = int(self.info_n.get()), int(self.info_part.get()), int(self.info_parts.get())
        lang_name = LANGS.get(self.info_lang.get(), next(iter(LANGS.values())))[0]
        brand = self.info_brand.get().strip()
        self.info_res.configure(text="Claude пишет сценарий…", fg=MUTED)
        style_key = self.info_style.get()
        cast = load_heroes()
        hint = getattr(self, "extra_hint", "")
        if style_key == "cartoon":
            hint = (hint or "") + CARTOON_HINT

        size_ = self.info_size.get()

        def work():
            r_ = gen_info_script(akey, topic, n, lang_name, part, parts, brand, hint, style_key, cast)
            if style_key == "cartoon" and anim2d is not None:
                try:
                    info_plan_2d(dict(r_, size=size_, lang=self.info_lang.get()), cast, akey, self.log)
                except Exception as ex_:
                    self.log(f"План 2D-кадров не получился ({str(ex_)[:80]}), будет простой")
            return r_

        def done(r):
            self.refresh_costs()
            folder = OUT_ROOT / time.strftime("info_%Y%m%d_%H%M%S")
            (folder / "audio").mkdir(parents=True, exist_ok=True)
            r["cast"] = merge_detected(r, cast, self.info_lang.get(), self.info_voice_value()) if style_key == "cartoon" else cast
            self.info, self.info_folder = r, folder
            self.info_save()
            self.info_refresh_list(0)
            self.info_res.configure(text=f"Готово: {len(r['scenes'])} сцен. «{r['title']}». "
                                         "Посмотрите кадры, поправьте и нажмите «Собрать видео».", fg=GOOD)
            self.log("ГОТОВО: сценарий инфо-видео написан")
            try:
                self.chars_refresh()
            except Exception:
                pass
        self.bg(work, done, self.info_write_btn)

    def info_refresh_list(self, sel=0):
        self.info_list.delete(0, "end")
        for k, s in enumerate((self.info or {}).get("scenes", []), 1):
            tp = INFO_TYPE_NAMES.get(s["visual"]["type"], s["visual"]["type"])
            self.info_list.insert("end", f"{k:>2}. [{tp}]  {s['narration'][:60]}")
        sc = (self.info or {}).get("scenes", [])
        if sc:
            sel = max(0, min(sel, len(sc) - 1))
            self.info_list.selection_clear(0, "end")
            self.info_list.selection_set(sel)
            self.info_list.see(sel)
            self.info_sel = sel
            self.info_show()
        else:
            self.info_sel = None

    def info_cur(self):
        sc = (self.info or {}).get("scenes", [])
        return sc[self.info_sel] if self.info_sel is not None and self.info_sel < len(sc) else None

    def info_select(self):
        ix = self.info_list.curselection()
        if not ix:
            return
        self.info_apply(refresh=False)
        self.info_sel = ix[0]
        self.info_show()

    def info_show(self):
        s = self.info_cur()
        if not s:
            return
        v = s["visual"]
        self.set_text(self.info_narr, s["narration"])
        for e, val in ((self.info_label, s.get("label", "")), (self.info_hl, ", ".join(s.get("hl", []))),
                       (self.info_vtitle, v.get("title", "")), (self.info_vvalue, v.get("value", ""))):
            e.delete(0, "end")
            e.insert(0, val)
        if v["type"] == "art":
            self.set_text(self.info_items, v.get("prompt", ""))
        elif v["type"] == "custom":
            self.set_text(self.info_items, json.dumps(v.get("shapes", []), ensure_ascii=False))
        else:
            self.set_text(self.info_items, "\n".join(v.get("items", [])))
        self.info_outfit_cb.set(next((k for k, v in SCENE_OUTFITS.items() if v == (s.get("outfit") or "")), "как в сценарии"))
        self.info_pose_cb2.set(next((k for k, v in SCENE_POSES.items() if v == (s.get("pose") or "")), "как в сценарии"))
        self.info_seat_cb.set(next((k for k, v in SCENE_SEATS.items() if v == (s.get("seat") or "")), "по умолчанию"))
        self.info_pov_cb.set(next((k for k, v in SCENE_POVS.items() if v == (s.get("pov") or "")), "нет"))
        self.info_anim_cb.set(INFO_ANIMS.get(s.get("anim", "auto"), "Авто"))
        self.info_cam_cb.set(INFO_CAMS.get(s.get("cam", "zoom_in"), "Наезд"))
        self.info_grade_cb.set(INFO_GRADES.get(s.get("grade", ""), "Нет"))
        self.info_amb_cb.set(INFO_AMBIENCE.get(s.get("ambience", ""), "Авто"))
        self.info_pose_cb.set(INFO_POSES.get(v.get("pose", ""), "Авто"))
        self.info_hud.delete(0, "end")
        self.info_hud.insert(0, s.get("hud", ""))
        for key, en_ in self.info_extra.items():
            en_.delete(0, "end")
            val_ = v.get("say", "") if key == "say" else s.get(key, "")
            en_.insert(0, ", ".join(val_) if isinstance(val_, list) else str(val_ or ""))
        vname = next((k for k, v_ in voices_for(self.info_lang.get()).items() if v_ == s.get("voice")), "Как у диктора")
        self.info_svoice_cb.set(vname)
        m_ = s.get("mood", "")
        self.info_smood_cb.set("Как у всех" if not m_ else next((k for k, v_ in MOODS.items() if v_ == m_), "Обычный"))
        self.info_srate.set(int(s.get("rate_off", 0)))
        self.info_spitch.set(int(s.get("pitch_off", 0)))
        self.set_text(self.info_fxbox, fx_to_text(s.get("fx")))
        self.info_type_cb.current(list(INFO_TYPE_NAMES).index(v["type"]) if v["type"] in INFO_TYPE_NAMES else 0)
        self.info_type_hint()
        self.info_preview()

    def info_apply(self, refresh=True):
        s = self.info_cur()
        if not s:
            return
        narr = self.info_narr.get("1.0", "end").strip()
        if narr != s["narration"]:
            s["narration"] = narr
            s["audio_dirty"] = True
        s["label"] = self.info_label.get().strip()[:34]
        s["hl"] = [x.strip() for x in self.info_hl.get().split(",") if x.strip()][:4]
        typ = self.info_type_key()
        raw = self.info_items.get("1.0", "end").strip()
        vis = {"type": typ, "title": self.info_vtitle.get().strip(), "value": self.info_vvalue.get().strip(),
               "items": [x.strip() for x in raw.splitlines() if x.strip()][:12]}
        if typ == "art":
            vis["items"] = []
            vis["prompt"] = raw[:500]
            if s["visual"].get("file") and s["visual"].get("prompt") == vis["prompt"]:
                vis["file"] = s["visual"]["file"]
            elif s["visual"].get("file"):
                vis["file"] = s["visual"]["file"]
        elif typ == "custom":
            try:
                vis["shapes"] = sanitize_shapes(json.loads(raw)) if raw else []
                vis["items"] = []
            except ValueError:
                vis["shapes"] = s["visual"].get("shapes", [])
                self.write_log("ОШИБКА: рисунок: неверный JSON, оставил прежний рисунок")
        pz = next((k for k, v_ in INFO_POSES.items() if v_ == self.info_pose_cb.get()), "")
        if pz:
            vis["pose"] = pz
        s["hud"] = self.info_hud.get().strip()[:18]
        s["chips"] = [c.strip()[:22] for c in self.info_extra["chips"].get().split(",") if c.strip()][:4]
        s["progress"] = self.info_extra["progress"].get().strip()[:8]
        s["stamp"] = self.info_extra["stamp"].get().strip()[:40]
        say_ = self.info_extra["say"].get().strip()[:90]
        if say_:
            vis["say"] = say_
        s["visual"] = vis
        s["anim"] = next((k for k, v_ in INFO_ANIMS.items() if v_ == self.info_anim_cb.get()), "auto")
        s["outfit"] = SCENE_OUTFITS.get(self.info_outfit_cb.get(), "")
        s["pose"] = SCENE_POSES.get(self.info_pose_cb2.get(), "")
        s["seat"] = SCENE_SEATS.get(self.info_seat_cb.get(), "")
        s["pov"] = SCENE_POVS.get(self.info_pov_cb.get(), "")
        s["cam"] = next((k for k, v_ in INFO_CAMS.items() if v_ == self.info_cam_cb.get()), "zoom_in")
        s["grade"] = next((k for k, v_ in INFO_GRADES.items() if v_ == self.info_grade_cb.get()), "")
        s["ambience"] = next((k for k, v_ in INFO_AMBIENCE.items() if v_ == self.info_amb_cb.get()), "")
        s["voice"] = voices_for(self.info_lang.get()).get(self.info_svoice_cb.get(), "")
        ml = self.info_smood_cb.get()
        s["mood"] = "" if ml == "Как у всех" else (MOODS.get(ml) or "plain")
        s["rate_off"], s["pitch_off"] = int(self.info_srate.get()), int(self.info_spitch.get())
        s["fx"] = parse_fx_text(self.info_fxbox.get("1.0", "end"))
        self.info_save()
        if refresh:
            self.info_type_hint()
            sel = self.info_sel
            self.info_list.delete(sel)
            tp = INFO_TYPE_NAMES.get(s["visual"]["type"], "")
            self.info_list.insert(sel, f"{sel + 1:>2}. [{tp}]  {s['narration'][:60]}")
            self.info_list.selection_set(sel)
            self.info_preview()

    def info_add(self):
        if not self.info:
            self.info = {"title": "", "description": "", "scenes": []}
            self.info_folder = OUT_ROOT / time.strftime("info_%Y%m%d_%H%M%S")
            (self.info_folder / "audio").mkdir(parents=True, exist_ok=True)
        self.info_apply(refresh=False)
        sc = norm_info_scene({"narration": "Новая фраза диктора.", "visual": {"type": "text", "title": "Новая сцена"}})
        at = (self.info_sel + 1) if self.info_sel is not None else len(self.info["scenes"])
        self.info["scenes"].insert(at, sc)
        self.info_save()
        self.info_refresh_list(at)

    def info_del(self):
        s = self.info_cur()
        if not s or not messagebox.askyesno("Удалить", "Удалить выбранную сцену?"):
            return
        self.info["scenes"].remove(s)
        self.info_save()
        self.info_refresh_list(self.info_sel or 0)

    def info_move(self, d):
        s = self.info_cur()
        if not s:
            return
        self.info_apply(refresh=False)
        sc, i = self.info["scenes"], self.info_sel
        j = i + d
        if 0 <= j < len(sc):
            sc[i], sc[j] = sc[j], sc[i]
            self.info_save()
            self.info_refresh_list(j)

    def info_redraw(self):
        s = self.info_cur()
        if not s:
            messagebox.showinfo("Инфо", "Сначала напишите сценарий или добавьте сцену.")
            return
        req = self.info_prompt.get("1.0", "end").strip()
        if not req:
            messagebox.showinfo("Инфо", "Опишите, что должно быть на рисунке.")
            return
        akey = self.akey.get().strip()
        if not akey:
            messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API» (кнопка вверху).")
            self.show_settings()
            return
        self.info_apply(refresh=False)
        lang_name = LANGS.get(self.info_lang.get(), next(iter(LANGS.values())))[0]
        snap = json.loads(json.dumps(s, ensure_ascii=False))
        self.info_res.configure(text="Claude рисует кадр…", fg=MUTED)

        def work():
            return ai_info_visual(akey, req, snap, lang_name)

        def done(r):
            vis, label = r
            s["visual"] = vis
            if label:
                s["label"] = label
            self.info_save()
            self.refresh_costs()
            self.info_refresh_list(self.info_sel or 0)
            self.info_res.configure(text="Кадр перерисован. Не нравится? Уточните промпт и нажмите снова.", fg=GOOD)
        self.bg(work, done, self.info_prompt_btn)

    @staticmethod
    def info_scene_words(s):
        v = s["visual"]
        if v["type"] == "objects":
            return split_words(v.get("items"))[:9]
        if v["type"] == "plan":
            out = []
            for it in v.get("items", [])[:4]:
                out += [x.strip() for x in re.split(r"[,;]", str(it).partition(":")[2]) if x.strip()]
            return out
        return []

    def info_set_world(self):
        if self.info is None:
            return
        self.info["world"] = "3d" if self.info_world_cb.get().startswith("3D") else "2d"
        self.info_save()
        apply_world(self.info)
        self.info_res.configure(text="Мир: " + self.info_world_cb.get() + ". Кадры перерисуются при следующем показе или рендере.", fg=MUTED)
        try:
            self.info_preview()
        except Exception:
            pass

    def info_director(self):
        if not self.info or not self.info.get("scenes"):
            messagebox.showinfo("Инфо", "Сначала напишите сценарий или добавьте сцены.")
            return
        akey = self.akey.get().strip()
        if not akey:
            messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API» (кнопка вверху).")
            self.show_settings()
            return
        self.info_apply(refresh=False)
        proj = self.info
        scenes = proj["scenes"]
        heroes = [c for c in migrate_cast(proj) if c.get("enabled", True)]
        lang = LANGS.get(proj.get("lang"), LANGS["Английский (США)"])[0]
        self.info_res.configure(text="Режиссёр расставляет голос, ритм, свет, камеру и массовку по всем сценам…", fg=MUTED)

        def work():
            return director_plan(akey, scenes, heroes, lang, lambda m: None)

        def done(r):
            if isinstance(r, Exception):
                self.info_res.configure(text="Ошибка режиссёра: " + str(r)[:160], fg=BAD)
                return
            plan, tones = r
            n = director_apply(proj, scenes, plan, tones)
            self.info_save()
            self.info_res.configure(text=f"Готово: режиссёр настроил {n} сцен (голос, скорость, свет, камера, массовка, одежда). Можно править вручную. "
                                         "Озвучку нужно сделать заново.", fg=GOOD)
            try:
                self.info_show()
            except Exception:
                pass

        self.bg(work, done)

    def info_style_lib(self):
        win = tk.Toplevel(self)
        win.title("Библиотека стилей")
        win.configure(bg=BG)
        win.geometry(f"{px(560)}x{px(460)}")
        lbl(win, "Стили из ваших видео хранятся здесь навсегда. Добавьте видео (файл или ссылку), Claude разберёт рисовку, камеру и свет.",
            FN.small, MUTED, wraplength=px(520), justify="left").pack(anchor="w", padx=px(12), pady=(px(10), px(6)))
        lb = tk.Listbox(win, height=10, bg=FIELD, fg="#eee", font=FN.body, activestyle="none")
        lb.pack(fill="both", expand=True, padx=px(12))
        info = lbl(win, "", FN.small, DIM, wraplength=px(520), justify="left")
        info.pack(anchor="w", padx=px(12), pady=(px(6), 0))
        items = lib_load()

        def refresh():
            lb.delete(0, "end")
            for it in items:
                lb.insert("end", f"{it.get('name')}  ·  {it.get('world', '2d').upper()}  ·  {it.get('charstyle') or '-'}  ·  {it.get('created', '')}")

        def sel():
            c = lb.curselection()
            return items[c[0]] if c else None

        def add(src):
            akey = self.akey.get().strip()
            if not akey:
                messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API».", parent=win)
                return
            info.configure(text="Claude разбирает видео…")
            folder = self.info_folder if getattr(self, "info_folder", None) else OUT_ROOT

            def work():
                return style_from_video(akey, src, folder, lambda m: None)

            def done(r):
                if isinstance(r, Exception):
                    info.configure(text="Ошибка: " + str(r)[:200], fg=BAD)
                    return
                items.append(r)
                lib_save(items)
                refresh()
                info.configure(text="Стиль добавлен: " + r["name"] + ". Выберите его и нажмите «Применить к проекту».", fg=GOOD)

            self.bg(work, done)

        def add_file():
            p = filedialog.askopenfilename(parent=win, filetypes=[("Видео", "*.mp4 *.mov *.mkv *.webm *.avi")])
            if p:
                add(p)

        def add_link():
            u = simpledialog.askstring("Ссылка", "Ссылка на видео:", parent=win)
            if u:
                add(u)

        def apply_():
            st = sel()
            if not st or self.info is None:
                messagebox.showinfo("Инфо", "Выберите стиль и откройте проект.", parent=win)
                return
            style_apply(self.info, st)
            apply_world(self.info)
            self.info_save()
            self.info_world_cb.set("3D (объёмный)" if self.info.get("world") == "3d" else "2D (плоский)")
            info.configure(text="Применено: " + st["name"] + ". Новые кадры будут в этом стиле (перепланируйте сцены, если уже были).", fg=GOOD)

        def delete():
            st = sel()
            if st and messagebox.askyesno("Удалить", "Удалить стиль из библиотеки?", parent=win):
                items.remove(st)
                lib_save(items)
                refresh()

        row = tk.Frame(win, bg=BG)
        row.pack(fill="x", padx=px(12), pady=px(10))
        for t_, f_, v_ in (("Из видео-файла", add_file, "primary"), ("Из ссылки", add_link, "ghost"),
                           ("Применить к проекту", apply_, "primary"), ("Удалить", delete, "ghost")):
            RBtn(row, t_, f_, variant=v_, height=30, pad=10, font=FN.small_b).pack(side="left", padx=(0, px(6)))
        refresh()

    def info_draw_icons(self):
        s = self.info_cur()
        if not s:
            return
        self.info_apply(refresh=False)
        words = self.info_scene_words(s)
        icons = (self.info or {}).setdefault("icons", {})
        lib = (self.info or {}).setdefault("snd_lib", {})
        todo = [w for w in words if find_object(w, icons) is None or
                (find_object_name(w) not in OBJECT_SOUNDS and w.strip().lower() not in lib)]
        if not todo:
            messagebox.showinfo("Инфо", "У всех предметов этой сцены уже есть значок и звук.")
            return
        akey = self.akey.get().strip()
        if not akey:
            messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API» (кнопка вверху).")
            self.show_settings()
            return
        self.info_res.configure(text="Claude рисует значки и придумывает звуки: " + ", ".join(todo), fg=MUTED)

        def work():
            return ai_draw_icons(akey, todo)

        def done(r):
            ic, sn = r
            icons.update(ic)
            lib.update(sn)
            self.info_save()
            self.refresh_costs()
            self.info_preview()
            self.info_res.configure(text=f"Готово: значков {len(ic)}, звуков {len(sn)}. Они сохранены в проекте.",
                                    fg=GOOD)
        self.bg(work, done)

    def info_voice_all(self):
        if not self.info_need():
            return
        self.info_apply(refresh=False)
        self.info_save()
        voice, okey = self.info_voice_value(), self.okey.get().strip()
        need_o = voice.startswith("openai:") or any(str(x.get("voice", "")).startswith("openai:") for x in self.info["scenes"])
        if need_o and not okey:
            messagebox.showinfo("Голоса", "Для голосов OpenAI вставьте ключ в окне «Ключи API».")
            self.show_settings()
            return
        folder, proj = self.info_folder, self.info
        self.info_res.configure(text="Озвучиваю все сцены…", fg=MUTED)

        def work():
            return info_voices_all(folder, proj, voice, okey, self.log)

        def done(r):
            self.info_save()
            self.info_preview()
            tot = sum(audio_duration(m) for m in r)
            self.info_res.configure(text=f"Озвучено сцен: {len(r)}, речь {tot / 60:.1f} мин. "
                                         "Теперь можно слушать любую сцену и собирать видео.", fg=GOOD)
            self.log("ГОТОВО: все сцены озвучены")
        self.bg(work, done, self.info_voice_btn)

    def info_split(self, everything):
        """Каждая фраза отдельным кадром; Claude подбирает рисунок по смыслу каждой фразы."""
        if not self.info_need():
            return
        self.info_apply(refresh=False)
        scenes = self.info["scenes"]
        idx = list(range(len(scenes))) if everything else ([self.info_sel] if self.info_sel is not None else [])
        new, made, items = [], [], []
        for i, sc in enumerate(scenes):
            ph = split_phrases(sc["narration"]) if i in idx else []
            if len(ph) < 2:
                new.append(sc)
                continue
            for j, t in enumerate(ph):
                c = json.loads(json.dumps(sc, ensure_ascii=False))
                c.update({"id": uuid.uuid4().hex[:8], "narration": t, "audio_dirty": True, "fx": [],
                          "label": sc.get("label", "") if j == 0 else "", "hl": []})
                c["visual"] = {"type": "text", "title": t[:40], "value": "", "items": []}
                new.append(c)
                made.append(c)
                items.append({"narration": t, "context": sc["narration"]})
        if not made:
            messagebox.showinfo("Инфо", "Нечего разбивать: в сценах по одной фразе.")
            return
        self.info["scenes"] = new
        self.info_save()
        self.info_refresh_list(min(self.info_sel or 0, len(new) - 1))
        akey = self.akey.get().strip()
        if not akey:
            self.info_res.configure(text=f"Разбито: {len(made)} кадров. Без ключа Anthropic рисунки не подобраны: "
                                         "напишите промпт кадра или вставьте ключ и нажмите «Разбить» ещё раз.", fg=MUTED)
            return
        lang_name = LANGS.get(self.info_lang.get(), next(iter(LANGS.values())))[0]
        self.info_res.configure(text=f"Разбито: {len(made)} кадров. Claude подбирает рисунок к каждой фразе…", fg=MUTED)

        def work():
            return ai_info_phrases(akey, items, lang_name)

        def done(r):
            for k, c in enumerate(made):
                n = r.get(k)
                if not n:
                    continue
                c["visual"], c["label"] = n["visual"], n["label"] or c.get("label", "")
                c["fx"], c["ambience"] = n["fx"], n["ambience"]
            self.info_save()
            self.refresh_costs()
            self.info_refresh_list(self.info_sel or 0)
            self.info_res.configure(text=f"Готово: {len(made)} кадров, у каждого свой рисунок по смыслу фразы.", fg=GOOD)
        self.bg(work, done)

    def info_open_sfx(self):
        open_path(user_sfx_dir())

    def info_ai_fx(self):
        if not self.info_need():
            return
        akey = self.akey.get().strip()
        if not akey:
            messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API» (кнопка вверху).")
            self.show_settings()
            return
        self.info_apply(refresh=False)
        scenes = json.loads(json.dumps(self.info["scenes"], ensure_ascii=False))
        self.info_res.configure(text="Claude расставляет звуки и эффекты…", fg=MUTED)

        def work():
            return ai_info_fx(akey, scenes)

        def done(r):
            for i, (amb, fx) in r.items():
                if 0 <= i < len(self.info["scenes"]):
                    self.info["scenes"][i]["ambience"] = amb if amb in INFO_AMBIENCE else ""
                    self.info["scenes"][i]["fx"] = fx
            self.info_save()
            self.refresh_costs()
            self.info_refresh_list(self.info_sel or 0)
            n = sum(len(v[1]) for v in r.values())
            self.info_res.configure(text=f"Готово: расставлено эффектов {n}. Кадр с эффектом видно на ползунке "
                                         "«Время кадра», звук слышно в «Послушать сцену».", fg=GOOD)
        self.bg(work, done, self.info_fx_btn)

    def info_dur(self, s):
        mp3 = self.info_folder / "audio" / f"{s['id']}.mp3" if self.info_folder else None
        try:
            if mp3 and mp3.exists() and not s.get("audio_dirty"):
                return info_scene_dur(audio_duration(mp3))
        except Exception:
            pass
        return info_scene_dur(max(1.5, len(s["narration"].split()) / 2.4))

    def info_preview_later(self):
        if self._info_after:
            self.after_cancel(self._info_after)
        self._info_after = self.after(90, self.info_preview)

    def info_preview(self):
        s = self.info_cur()
        if not s:
            return
        W, H = INFO_SIZES.get(self.info_size.get(), (720, 1280))
        k = 300 / max(W, H) if H >= W else 480 / W
        pw, ph = int(W * k), int(H * k)
        try:
            register_cast(self.info_cast())
            set_art_dir(self.info_folder)
            dur = self.info_dur(s)
            if self.info_style.get() == "cartoon" and anim2d is not None:
                cast_ = self.info_cast()
                heroes_ = [c for c in cast_ if c.get("enabled", True)]
                txt_ = plain_text(s["narration"], cast_) or s["narration"]
                idx_ = (self.info or {}).get("scenes", []).index(s) if s in (self.info or {}).get("scenes", []) else 0
                spec_ = anim2d.norm_spec(with_outfit(s.get("spec2d_raw") or anim2d.auto_spec(txt_, heroes_, idx_), s), heroes_, txt_, idx_, H >= W)
                cs_ = anim2d.build_scene(spec_, pw, ph, dur, None, 7 + idx_)
                sc = CartoonInfoScene(s, dur, pw, ph, cs_, cast_, theme=self.info_theme.get(), icons=(self.info or {}).get("icons"),
                                      style="cartoon", trans="cut", prev_img=None, capmode=self.info_capmode.get(),
                                      clock=parse_clock(self.info_clock.get(), self.info_clock_note.get()), t_off=0.0)
            else:
                sc = InfoScene(s, dur, pw, ph, self.info_theme.get(), None, (self.info or {}).get("icons"),
                               self.info_style.get(), "cut", None, self.info_capmode.get(),
                               parse_clock(self.info_clock.get(), self.info_clock_note.get()), 0.0)
            img = sc.frame(dur * self.info_t.get() / 100.0)
            self._info_img = ImageTk.PhotoImage(img)
            self.info_canvas.configure(image=self._info_img)
        except Exception as e:
            self.write_log(f"ОШИБКА: кадр не нарисовался: {e}")

    def info_listen(self):
        s = self.info_cur()
        if not s:
            return
        self.info_apply(refresh=False)
        voice, okey = self.info_voice_value(), self.okey.get().strip()
        if voice.startswith("openai:") and not okey:
            messagebox.showinfo("Голоса", "Для голосов OpenAI вставьте ключ в окне «Ключи API».")
            self.show_settings()
            return
        self.info_save()
        folder, proj = self.info_folder, self.info
        sounds_on = bool(self.info_sounds.get())
        svoice = s.get("voice") or voice
        if svoice.startswith("openai:") and not okey:
            messagebox.showinfo("Голоса", "Для голосов OpenAI вставьте ключ в окне «Ключи API».")
            self.show_settings()
            return
        if not hasattr(self, "_vaudio"):
            self._vaudio = AudioOut()
        self._vaudio.stop()

        def work():
            if proj.get("style") == "cartoon":
                mp3 = cartoon_voice(s, folder, svoice, okey, self.log, info_scene_tune(s, proj), proj.get("polish", True),
                                    proj.get("cast") if proj.get("cast") is not None else load_heroes())
                dur = max(0.9, audio_duration(mp3) + 0.04)
            else:
                mp3 = info_voice(s, folder, svoice, okey, self.log, info_scene_tune(s, proj), proj.get("polish", True))
                dur = info_scene_dur(audio_duration(mp3))
            src = info_scene_mix(folder, s, mp3, dur, 0, info_all_events(s, dur, proj), sounds_on)
            wav = OUT_ROOT / "voice_samples" / "info_preview.wav"
            wav.parent.mkdir(parents=True, exist_ok=True)
            run(["ffmpeg", "-y", "-i", src, "-ar", "22050", "-ac", "1", "-c:a", "pcm_s16le", wav])
            return wav

        def done(wav):
            self.info_save()
            self.info_preview()
            self._vaudio.play(wav, 0.0, wav.parent)
        self.bg(work, done)

    def info_build(self):
        if not self.info_need():
            return
        self.info_apply(refresh=False)
        voice, okey = self.info_voice_value(), self.okey.get().strip()
        if voice.startswith("openai:") and not okey:
            messagebox.showinfo("Голоса", "Для голосов OpenAI вставьте ключ в окне «Ключи API».")
            self.show_settings()
            return
        if self.info_style.get() == "cartoon" and self.info_aibg.get() and not okey:
            messagebox.showinfo("Фоны", "Для ИИ-фонов вставьте ключ OpenAI в окне «Ключи API».")
            self.show_settings()
            return
        self.info_save()
        folder, proj, tune = self.info_folder, self.info, self.info_tune()
        music = self.info_music.get() or None
        akey_ = self.akey.get().strip()
        self.info_res.configure(text="Собираю видео, это займёт несколько минут…", fg=MUTED)

        def work():
            return render_info_video(folder, proj, voice, okey, self.log, tune, music, akey=akey_)

        def done(out):
            self.info_save()
            self.info_res.configure(text=f"Готово: {out}", fg=GOOD)
            self.log("ГОТОВО: инфо-видео собрано")
            open_path(folder)
        self.bg(work, done, self.info_build_btn)

    def info_open(self):
        p = filedialog.askopenfilename(title="Проект инфо-видео", initialdir=str(OUT_ROOT),
                                       filetypes=[("Проект", "info.json")])
        if not p:
            return
        try:
            data = json.loads(Path(p).read_text(encoding="utf-8"))
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось открыть: {e}")
            return
        self.info, self.info_folder = data, Path(p).parent
        if data.get("lang") in LANGS:
            self.info_lang.set(data["lang"])
            self.info_lang_cb.set(data["lang"])
            self.info_on_lang()
        if data.get("voice") in list(self.info_voice_cb["values"]):
            self.info_voice_cb.set(data["voice"])
        self.info_aibg.set(bool(data.get("aibg")))
        self.info_cs_cb.set(next((k for k, v in INFO_CS_LABELS.items() if v == (data.get("charstyle") or "")), "Как в рисовке по умолчанию"))
        st_ = data.get("style") or "night"
        self.info_style.set(st_)
        self.info_style_cb.set(INFO_STYLES.get(st_, INFO_STYLES["night"])["name"])
        self.info_style_note.configure(text=INFO_STYLES.get(st_, INFO_STYLES["night"])["note"])
        ar_ = data.get("art") or {}
        self.set_text(self.art_style_txt, ar_.get("style") or ART_DEFAULT_STYLE)
        self.set_text(self.art_hero_txt, ar_.get("hero") or "")
        if st_ == "art":
            self.art_box.pack(anchor="w", fill="x", after=self.info_style_note)
            self.art_cost_update()
        else:
            self.art_box.pack_forget()
        tr_ = data.get("trans") or "push"
        self.info_trans.set(tr_)
        self.info_trans_cb.set(INFO_TRANS.get(tr_, INFO_TRANS["push"]))
        self.info_clock.delete(0, "end")
        self.info_clock.insert(0, data.get("clock", ""))
        self.info_clock_note.delete(0, "end")
        self.info_clock_note.insert(0, data.get("clock_note", ""))
        for var, key in ((self.info_capmode, "capmode"), (self.info_polish, "polish"),
                         (self.info_size, "size"), (self.info_theme, "theme"), (self.info_mood, "mood"),
                         (self.info_tempo, "tempo"), (self.info_music, "music"), (self.info_sounds, "sounds"),
                         (self.info_objsnd, "objsounds")):
            if key in data:
                try:
                    var.set(data[key])
                except Exception:
                    pass
        self.info_music_lbl.configure(text=Path(self.info_music.get()).name[:30] if self.info_music.get() else "нет")
        self.info_brand.delete(0, "end")
        self.info_brand.insert(0, data.get("brand", ""))
        self.set_text(self.info_topic, data.get("topic", ""))
        self.info_refresh_list(0)

    # ================================================================ вкладка «Персонажи»
    def build_chars_page(self, page):
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        sf = ScrollFrame(page)
        sf.grid(row=0, column=0, sticky="nsew", padx=px(24), pady=(px(24), px(14)))
        body = tk.Frame(sf.inner, bg=BG)
        body.pack(fill="both", expand=True)
        self.chars = []
        self.chars_sel = None
        c1 = card(body)
        c1.pack(fill="x")
        ci = tk.Frame(c1, bg=CARD)
        ci.pack(fill="x", padx=px(20), pady=px(18))
        lbl(ci, "Персонажи и голоса", FN.h2).pack(anchor="w")
        lbl(ci, "Здесь голос диктора и голос каждого героя. Герои, которые говорят в сценарии («Имя: реплика»), "
                "находятся сами. Голоса бывают бесплатные Microsoft, OpenAI и ваши голоса Lumean "
                "(ключ и ID голосов добавляются в окне «Ключи API»). Цвет худи и шапка влияют на 2D-мультфильм.",
            FN.small, MUTED, wraplength=px(900), justify="left").pack(anchor="w", pady=(px(2), px(12)))
        nr = tk.Frame(ci, bg=CARD)
        nr.pack(fill="x")
        lbl(nr, "Диктор", FN.bold).pack(side="left")
        self.chars_nar_cb = ttk.Combobox(nr, values=[], state="readonly", width=34, style="Dark.TCombobox", font=FN.base)
        self.chars_nar_cb.pack(side="left", padx=(px(12), px(8)))
        self.chars_nar_cb.bind("<<ComboboxSelected>>", lambda e: self.chars_set_narrator())
        RBtn(nr, "Послушать", lambda: self.chars_listen(self.chars_nar_cb.get()), variant="secondary", height=32, pad=12,
             font=FN.small_b).pack(side="left")
        c2 = card(body)
        c2.pack(fill="x", pady=(px(14), 0))
        cj = tk.Frame(c2, bg=CARD)
        cj.pack(fill="x", padx=px(20), pady=px(18))
        top = tk.Frame(cj, bg=CARD)
        top.pack(fill="x")
        lbl(top, "Герои", FN.h2).pack(side="left")
        RBtn(top, "Найти героев в сценарии", self.chars_detect, variant="secondary", height=30, pad=12,
             font=FN.small_b).pack(side="right")
        RBtn(top, "+ Герой", self.chars_add, variant="ghost", height=30, pad=12, font=FN.small_b).pack(side="right", padx=(0, px(6)))
        RBtn(top, "Удалить", self.chars_del, variant="ghost", height=30, pad=12, font=FN.small_b).pack(side="right", padx=(0, px(6)))
        row = tk.Frame(cj, bg=CARD)
        row.pack(fill="x", pady=(px(10), 0))
        self.chars_list = tk.Listbox(row, width=24, height=11, bg=FIELD, fg=TEXT, bd=0, highlightthickness=1,
                                     highlightbackground=BORDER, selectbackground=ACCENT, selectforeground=ON_ACCENT,
                                     font=FN.base, exportselection=False, activestyle="none")
        self.chars_list.pack(side="left", anchor="n")
        self.chars_list.bind("<<ListboxSelect>>", lambda e: self.chars_select())
        ed = tk.Frame(row, bg=CARD)
        ed.pack(side="left", padx=(px(20), 0), anchor="n")
        self.chars_name = make_entry(ed)
        self.chars_name.configure(width=30)
        lbl(ed, "Имя (как в тексте перед двоеточием)", FN.small, MUTED).pack(anchor="w")
        self.chars_name.pack(anchor="w", ipady=px(4), pady=(px(3), px(8)))
        lbl(ed, "Голос", FN.small, MUTED).pack(anchor="w")
        self.chars_voice_cb = ttk.Combobox(ed, values=[], state="readonly", width=34, style="Dark.TCombobox", font=FN.base)
        self.chars_voice_cb.pack(anchor="w", pady=(px(3), px(8)))
        r2 = tk.Frame(ed, bg=CARD)
        r2.pack(anchor="w")
        boxes = []
        for title_, vals_ in (("Цвет худи", list(CHAR_COLORS)), ("Шапка", list(CHAR_HATS)), ("Цвет шапки", list(CHAR_HAT_COLORS))):
            f_ = tk.Frame(r2, bg=CARD)
            f_.pack(side="left", padx=(0, px(10)))
            lbl(f_, title_, FN.small, MUTED).pack(anchor="w")
            cb_ = ttk.Combobox(f_, values=vals_, state="readonly", width=14, style="Dark.TCombobox", font=FN.base)
            cb_.pack(anchor="w", pady=(px(3), 0))
            boxes.append(cb_)
        self.chars_color_cb, self.chars_hat_cb, self.chars_hatc_cb = boxes
        r2b = tk.Frame(ed, bg=CARD)
        r2b.pack(anchor="w", pady=(px(8), 0))
        boxes2 = []
        for title_, vals_, w_ in (("Рисовка героя", list(CHAR_STYLE_LABELS), 24), ("Цвет кожи", list(CHAR_SKINS), 14), ("Аксессуар", list(CHAR_ACCS), 10)):
            f_ = tk.Frame(r2b, bg=CARD)
            f_.pack(side="left", padx=(0, px(10)))
            lbl(f_, title_, FN.small, MUTED).pack(anchor="w")
            cb_ = ttk.Combobox(f_, values=vals_, state="readonly", width=w_, style="Dark.TCombobox", font=FN.base)
            cb_.pack(anchor="w", pady=(px(3), 0))
            cb_.bind("<<ComboboxSelected>>", lambda e: self.chars_preview())
            boxes2.append(cb_)
        self.chars_style_cb, self.chars_skin_cb, self.chars_acc_cb = boxes2
        for cb_ in (self.chars_color_cb, self.chars_hat_cb, self.chars_hatc_cb):
            cb_.bind("<<ComboboxSelected>>", lambda e: self.chars_preview())
        r2c = tk.Frame(ed, bg=CARD)
        r2c.pack(anchor="w", pady=(px(8), 0))
        fo_ = tk.Frame(r2c, bg=CARD)
        fo_.pack(side="left", padx=(0, px(10)))
        lbl(fo_, "Одежда по ситуации (форма)", FN.small, MUTED).pack(anchor="w")
        self.chars_outfit_cb = ttk.Combobox(fo_, values=list(CHAR_OUTFITS), state="readonly", width=34, style="Dark.TCombobox", font=FN.base)
        self.chars_outfit_cb.pack(anchor="w", pady=(px(3), 0))
        self.chars_outfit_cb.bind("<<ComboboxSelected>>", lambda e: self.chars_preview())
        RBtn(r2c, "Переодеть", self.chars_next_outfit, variant="secondary", height=34, pad=14, font=FN.small_b).pack(side="left", pady=(px(18), 0))
        self.chars_lock_var = tk.BooleanVar(value=True)
        tk.Checkbutton(r2c, text="держать на всех кадрах", variable=self.chars_lock_var, bg=CARD, fg=MUTED, selectcolor=FIELD,
                       activebackground=CARD, activeforeground=MUTED, font=FN.small, command=self.chars_preview).pack(side="left", padx=(px(10), 0), pady=(px(18), 0))
        r3 = tk.Frame(ed, bg=CARD)
        r3.pack(anchor="w", pady=(px(8), 0))
        lbl(r3, "Тон голоса", FN.small, MUTED).pack(side="left")
        self.chars_tone_cb = ttk.Combobox(r3, values=list(CHAR_TONES), state="readonly", width=14, style="Dark.TCombobox", font=FN.base)
        self.chars_tone_cb.pack(side="left", padx=(px(8), 0))
        br = tk.Frame(ed, bg=CARD)
        br.pack(anchor="w", pady=(px(12), 0))
        RBtn(br, "Сохранить героя", self.chars_apply, variant="primary", height=34, pad=14, font=FN.small_b).pack(side="left")
        RBtn(br, "Послушать голос", lambda: self.chars_listen(self.chars_voice_cb.get()), variant="secondary", height=34, pad=14,
             font=FN.small_b).pack(side="left", padx=(px(8), 0))
        pvf = tk.Frame(row, bg=CARD)
        pvf.pack(side="left", padx=(px(20), 0), anchor="n")
        lbl(pvf, "Так выглядит", FN.small, MUTED).pack(anchor="w")
        self.chars_prev = tk.Label(pvf, bg=FIELD, width=24, height=14)
        self.chars_prev.pack(anchor="w", pady=(px(3), 0))
        self._chars_photo = None
        self.chars_note = lbl(cj, "", FN.small, GOOD, wraplength=px(900), justify="left")
        self.chars_note.pack(anchor="w", pady=(px(10), 0))

    def chars_lang(self):
        try:
            return self.info_lang.get()
        except Exception:
            return "Русский"

    def chars_voice_labels(self):
        return list(voices_for(self.chars_lang()))

    def chars_label_of(self, vid):
        return next((k for k, v in voices_for(self.chars_lang()).items() if v == vid), "")

    def chars_refresh_voices(self):
        vals = self.chars_voice_labels()
        self.chars_nar_cb.configure(values=vals)
        self.chars_voice_cb.configure(values=vals)

    def chars_refresh(self):
        self.chars = [h for h in self.info_cast() if isinstance(h, dict)]
        self.chars_refresh_voices()
        try:
            cur = self.info_voice_cb.get()
        except Exception:
            cur = ""
        self.chars_nar_cb.set(cur)
        self.chars_list.delete(0, "end")
        for h in self.chars:
            self.chars_list.insert("end", str(h.get("name", "")))
        if self.chars:
            ix = min(self.chars_sel or 0, len(self.chars) - 1)
            self.chars_list.selection_set(ix)
            self.chars_sel = ix
            self.chars_fill(self.chars[ix])
        else:
            self.chars_sel = None
            self.chars_fill({})
        proj_ = " проекта" if self.info else " из библиотеки"
        self.chars_note.configure(text=f"Персонажей{proj_}: {len(self.chars)}", fg=MUTED)

    def chars_fill(self, h):
        self.chars_name.delete(0, "end")
        self.chars_name.insert(0, str(h.get("name", "")))
        self.chars_voice_cb.set(self.chars_label_of(h.get("voice", "")))
        self.chars_color_cb.set(next((k for k, v in CHAR_COLORS.items() if v == h.get("color2d")), ""))
        self.chars_hat_cb.set(next((k for k, v in CHAR_HATS.items() if v == (h.get("hat2d") or "")), "нет"))
        self.chars_hatc_cb.set(next((k for k, v in CHAR_HAT_COLORS.items() if v == h.get("hatcolor2d")), "жёлтый"))
        self.chars_tone_cb.set(next((k for k, v in CHAR_TONES.items() if v == int(h.get("pitch_off") or 0)), "обычный"))
        self.chars_style_cb.set(next((k for k, v in CHAR_STYLE_LABELS.items() if v == (h.get("style2d") or "")), "как у всех"))
        self.chars_skin_cb.set(next((k for k, v in CHAR_SKINS.items() if v == (h.get("skin2d") or "")), "как в рисовке"))
        self.chars_acc_cb.set(next((k for k, v in CHAR_ACCS.items() if v == (h.get("acc2d") or "")), "нет"))
        self.chars_outfit_cb.set(next((k for k, v in CHAR_OUTFITS.items() if v == (h.get("outfit2d") or "")), "как есть (без формы)"))
        self.chars_lock_var.set(bool(h.get("outfit_lock", bool(h.get("outfit2d")))))
        self.chars_preview(h)

    def chars_ui_hero(self, h=None):
        """Герой с учётом того, что сейчас выбрано в полях (для превью и сохранения)."""
        h = dict(h if h is not None else (self.chars[self.chars_sel] if self.chars_sel is not None and self.chars_sel < len(self.chars) else {}))
        h["name"] = self.chars_name.get().strip() or h.get("name") or "Герой"
        for key, cb_, tab_ in (("color2d", self.chars_color_cb, CHAR_COLORS), ("style2d", self.chars_style_cb, CHAR_STYLE_LABELS),
                               ("skin2d", self.chars_skin_cb, CHAR_SKINS), ("acc2d", self.chars_acc_cb, CHAR_ACCS)):
            v = tab_.get(cb_.get(), "")
            if v:
                h[key] = v
            else:
                h.pop(key, None)
        hat = CHAR_HATS.get(self.chars_hat_cb.get(), "")
        if hat:
            h["hat2d"] = hat
            h["hatcolor2d"] = CHAR_HAT_COLORS.get(self.chars_hatc_cb.get(), "#F2C230")
        else:
            h.pop("hat2d", None)
            h.pop("hatcolor2d", None)
        of_ = CHAR_OUTFITS.get(self.chars_outfit_cb.get(), "")
        if of_:
            h["outfit2d"] = of_
            h["outfit_lock"] = bool(self.chars_lock_var.get())
        else:
            h.pop("outfit2d", None)
            h.pop("outfit_lock", None)
        return h

    def chars_next_outfit(self):
        """Кнопка «Переодеть»: следующий наряд по кругу, сразу видно на картинке."""
        vals = list(CHAR_OUTFITS)
        cur = self.chars_outfit_cb.get()
        i = vals.index(cur) if cur in vals else 0
        self.chars_outfit_cb.set(vals[(i + 1) % len(vals)])
        self.chars_lock_var.set(True)
        self.chars_preview()

    def chars_preview(self, h=None):
        """Маленький кадр: герой в выбранной рисовке (рисуется тем же движком, что и видео)."""
        if anim2d is None:
            return
        try:
            hero = self.chars_ui_hero(h)
            anim2d._CHARSTYLE["default"] = (self.info or {}).get("charstyle") or ""
            apply_world((self.info or {}))
            spec = {"bg": "room", "chars": [{"who": hero["name"], "x": 0.5, "shot": "medium", "expr": ["happy"], "gesture": ["wave"]}]}
            spec = anim2d.norm_spec(spec, [hero], "", 0, True)
            spec["names"] = False
            im = anim2d.build_scene(spec, 288, 512, 2.0, None, 1).frame(0.7).convert("RGB").resize((180, 320), Image.LANCZOS)
            self._chars_photo = ImageTk.PhotoImage(im)
            self.chars_prev.configure(image=self._chars_photo, width=180, height=320)
        except Exception:
            pass

    def chars_select(self):
        ix = self.chars_list.curselection()
        if not ix:
            return
        self.chars_sel = ix[0]
        if ix[0] < len(self.chars):
            self.chars_fill(self.chars[ix[0]])

    def chars_commit(self):
        if self.info is not None:
            self.info["cast"] = self.chars
            self.info_save()
        else:
            save_heroes(self.chars)

    def chars_apply(self):
        if self.chars_sel is None or self.chars_sel >= len(self.chars):
            self.chars_add()
            return
        h = self.chars[self.chars_sel]
        nm = self.chars_name.get().strip()
        if not nm:
            messagebox.showinfo("Персонажи", "Впишите имя героя.")
            return
        h["name"] = nm
        vid = voices_for(self.chars_lang()).get(self.chars_voice_cb.get(), "")
        if vid:
            h["voice"] = vid
        col = CHAR_COLORS.get(self.chars_color_cb.get())
        if col:
            h["color2d"] = col
        else:
            h.pop("color2d", None)
        hat = CHAR_HATS.get(self.chars_hat_cb.get(), "")
        if hat:
            h["hat2d"] = hat
            h["hatcolor2d"] = CHAR_HAT_COLORS.get(self.chars_hatc_cb.get(), "#F2C230")
        else:
            h.pop("hat2d", None)
            h.pop("hatcolor2d", None)
        for key, cb_, tab_ in (("style2d", self.chars_style_cb, CHAR_STYLE_LABELS), ("skin2d", self.chars_skin_cb, CHAR_SKINS), ("acc2d", self.chars_acc_cb, CHAR_ACCS)):
            v_ = tab_.get(cb_.get(), "")
            if v_:
                h[key] = v_
            else:
                h.pop(key, None)
        of_ = CHAR_OUTFITS.get(self.chars_outfit_cb.get(), "")
        if of_:
            h["outfit2d"] = of_
            h["outfit_lock"] = bool(self.chars_lock_var.get())
        else:
            h.pop("outfit2d", None)
            h.pop("outfit_lock", None)
        po = CHAR_TONES.get(self.chars_tone_cb.get(), 0)
        if po:
            h["pitch_off"] = po
        else:
            h.pop("pitch_off", None)
        h.setdefault("enabled", True)
        self.chars_commit()
        self.chars_list.delete(self.chars_sel)
        self.chars_list.insert(self.chars_sel, nm)
        self.chars_list.selection_set(self.chars_sel)
        self.chars_note.configure(text=f"Сохранено: {nm}", fg=GOOD)

    def chars_add(self):
        self.chars.append({"name": f"Герой {len(self.chars) + 1}", "base": "hero", "enabled": True,
                           "voice": voices_for(self.chars_lang()).get(self.chars_nar_cb.get(), "")})
        self.chars_commit()
        self.chars_sel = len(self.chars) - 1
        self.chars_refresh()

    def chars_del(self):
        if self.chars_sel is None or self.chars_sel >= len(self.chars):
            return
        nm = self.chars[self.chars_sel].get("name", "")
        if not messagebox.askyesno("Персонажи", f"Удалить героя «{nm}»?"):
            return
        del self.chars[self.chars_sel]
        self.chars_sel = 0
        self.chars_commit()
        self.chars_refresh()

    def chars_set_narrator(self):
        v = self.chars_nar_cb.get()
        try:
            self.info_voice_cb.set(v)
            if self.info:
                self.info_save()
            self.chars_note.configure(text="Голос диктора выбран: " + v, fg=GOOD)
        except Exception:
            pass

    def chars_detect(self):
        if not self.info or not self.info.get("scenes"):
            messagebox.showinfo("Персонажи", "Сначала напишите сценарий во вкладке «Инфо». Тогда я найду героев по строкам «Имя: реплика».")
            return
        before = len(self.chars)
        narr = voices_for(self.chars_lang()).get(self.chars_nar_cb.get(), "")
        self.chars = merge_detected(self.info, self.chars, self.chars_lang(), narr)
        self.chars_commit()
        self.chars_refresh()
        self.chars_note.configure(text=f"Найдено новых героев: {len(self.chars) - before}. Проверьте голоса и нажмите «Послушать».", fg=GOOD)

    def chars_listen(self, label):
        vid = voices_for(self.chars_lang()).get(label, "")
        if not vid:
            messagebox.showinfo("Персонажи", "Сначала выберите голос.")
            return
        okey = self.okey.get().strip()
        if vid.startswith("openai:") and not okey:
            messagebox.showinfo("Голоса", "Для голосов OpenAI вставьте ключ в окне «Ключи API».")
            self.show_settings()
            return
        if vid.startswith("eleven:") and not ELEVEN.get("key"):
            messagebox.showinfo("Голоса", "Для голосов ElevenLabs вставьте ключ в окне «Ключи API».")
            self.show_settings()
            return
        if vid.startswith("gemini:") and not GEMINI.get("key"):
            messagebox.showinfo("Голоса", "Для голосов Gemini вставьте ключ Google AI Studio в окне «Ключи API» (aistudio.google.com/apikey).")
            self.show_settings()
            return
        if vid.startswith("lumean:") and not LUMEAN.get("key"):
            messagebox.showinfo("Голоса", "Для голосов Lumean вставьте ключ в окне «Ключи API».")
            self.show_settings()
            return
        if not hasattr(self, "_vaudio"):
            self._vaudio = AudioOut()
        self._vaudio.stop()
        ru = self.chars_lang().startswith("Рус")
        text = "Привет! Это проверка моего голоса. Как слышно?" if ru else "Hello! This is a test of my voice. Can you hear me?"

        def work():
            d = OUT_ROOT / "voice_samples"
            d.mkdir(parents=True, exist_ok=True)
            mp3 = d / "chars_preview.mp3"
            make_voice(text, vid, mp3, okey, self.log, "", False)
            wav = d / "chars_preview.wav"
            run(["ffmpeg", "-y", "-i", mp3, "-ar", "22050", "-ac", "1", "-c:a", "pcm_s16le", wav])
            return wav

        def done(wav):
            self._vaudio.play(wav, 0.0, wav.parent)
        self.bg(work, done)

    def info_cast(self):
        """Персонажи проекта (у проекта свои голоса и внешность), плюс герои из библиотеки, которых в проекте ещё нет."""
        out = [h for h in ((self.info or {}).get("cast") or []) if isinstance(h, dict)]
        have = {str(h.get("name")).lower() for h in out}
        for h in load_heroes():
            if str(h.get("name") or "").lower() not in have:
                out.append(h)
        return out

    def info_heroes(self):
        """Библиотека героев: создать, поправить, удалить. Сохраняется в heroes.json и работает во всех роликах."""
        dlg = tk.Toplevel(self)
        dlg.title("Мои герои")
        dlg.configure(bg=CARD)
        dlg.transient(self)
        heroes = load_heroes()
        cur = {"i": None}
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(24), pady=px(20))
        lbl(box, "Мои герои", FN.h2).pack(anchor="w")
        lbl(box, "Герой рисуется одинаково во всех роликах. Напишите его имя в поле «Кто в кадре» "
                 "(или пусть Claude сам вставит имена). Главный герой заменяет стандартного «hero».",
            FN.small, MUTED, wraplength=px(620), justify="left").pack(anchor="w", pady=(px(2), px(10)))
        row = tk.Frame(box, bg=CARD)
        row.pack(fill="x")
        left = tk.Frame(row, bg=CARD)
        left.pack(side="left", anchor="n")
        lb = tk.Listbox(left, width=20, height=14, bg=FIELD, fg=TEXT, bd=0, highlightthickness=1,
                        highlightbackground=BORDER, selectbackground=ACCENT, selectforeground=ON_ACCENT,
                        font=FN.base, exportselection=False)
        lb.pack()
        mid = tk.Frame(row, bg=CARD)
        mid.pack(side="left", padx=px(16), anchor="n")
        prev = tk.Label(row, bg="#2a3550", width=px(190) // 8, height=px(280) // 16)
        prev.pack(side="left", anchor="n")

        base_names = {"hero": "Парень", "old": "Пожилой", "kid": "Ребёнок", "woman": "Женщина"}
        v_name = tk.StringVar()
        v_base = tk.StringVar(value="Парень")
        v_hair = tk.StringVar(value="тёмно-каштановые")
        v_jk = tk.StringVar(value="синяя")
        v_pn = tk.StringVar(value="серая")
        v_skin = tk.StringVar(value="тёплая")
        v_hs = tk.StringVar(value="короткие")
        v_hat = tk.StringVar(value="нет")
        v_gl, v_bd, v_sc, v_main = (tk.BooleanVar(value=False) for _ in range(4))

        def field(title, widget):
            lbl(mid, title, FN.small, MUTED).pack(anchor="w", pady=(px(6), px(2)))
            widget.pack(anchor="w", fill="x")

        e = make_entry(mid)
        e.configure(textvariable=v_name, width=24)
        field("Имя героя", e)

        def cb(var, vals):
            c = ttk.Combobox(mid, textvariable=var, values=list(vals), state="readonly", width=22,
                             style="Dark.TCombobox", font=FN.base)
            c.bind("<<ComboboxSelected>>", lambda ev: refresh_prev())
            return c
        field("Кто это", cb(v_base, base_names.values()))
        field("Волосы", cb(v_hair, HERO_COLORS))
        field("Причёска", cb(v_hs, HERO_HAIR))
        field("Куртка", cb(v_jk, HERO_CLOTHES))
        field("Штаны", cb(v_pn, HERO_CLOTHES))
        field("Кожа", cb(v_skin, HERO_SKIN))
        field("Головной убор", cb(v_hat, HERO_HATS))
        tg = tk.Frame(mid, bg=CARD)
        tg.pack(anchor="w", pady=(px(8), 0))
        for text, var in (("Очки", v_gl), ("Борода", v_bd), ("Шарф", v_sc), ("Главный", v_main)):
            f = tk.Frame(tg, bg=CARD)
            f.pack(side="left", padx=(0, px(10)))
            lbl(f, text, FN.small, MUTED).pack()
            Toggle(f, var).pack()
            var.trace_add("write", lambda *a: refresh_prev())

        def draft():
            return dict(name=v_name.get().strip() or "новый", base=_inv(base_names, v_base.get()) or "hero",
                        hair=HERO_COLORS.get(v_hair.get()), jacket=HERO_CLOTHES.get(v_jk.get()),
                        pants=HERO_CLOTHES.get(v_pn.get()), skin=HERO_SKIN.get(v_skin.get()),
                        hair_style=HERO_HAIR.get(v_hs.get()), glasses=v_gl.get(), beard=v_bd.get(),
                        hat=HERO_HATS.get(v_hat.get()), scarf=v_sc.get(), main=v_main.get())

        def refresh_prev():
            try:
                d = draft()
                register_cast([d])
                im = char_img(250, d["name"].lower(), theme_for(self.info_style.get(), self.info_theme.get()),
                              "idle", 0.3, False, False).convert("RGBA")
                bg = Image.new("RGBA", im.size, "#707a90")
                bg.alpha_composite(im)
                self._hero_img = ImageTk.PhotoImage(bg.convert("RGB"))
                prev.configure(image=self._hero_img, width=bg.width, height=bg.height)
            except Exception as ex:
                self.write_log(f"ОШИБКА: герой не нарисовался: {ex}")

        def fill(h):
            v_name.set(h.get("name", ""))
            v_base.set(base_names.get(h.get("base"), "Парень"))
            v_hair.set(_inv(HERO_COLORS, h.get("hair")) or "тёмно-каштановые")
            v_jk.set(_inv(HERO_CLOTHES, h.get("jacket")) or "синяя")
            v_pn.set(_inv(HERO_CLOTHES, h.get("pants")) or "серая")
            v_skin.set(_inv(HERO_SKIN, h.get("skin")) or "тёплая")
            v_hs.set(_inv(HERO_HAIR, h.get("hair_style")) or "короткие")
            v_hat.set(_inv(HERO_HATS, h.get("hat") or "") or "нет")
            v_gl.set(bool(h.get("glasses")))
            v_bd.set(bool(h.get("beard")))
            v_sc.set(bool(h.get("scarf")))
            v_main.set(bool(h.get("main")))
            refresh_prev()

        def reload(sel=None):
            lb.delete(0, "end")
            for h in heroes:
                lb.insert("end", ("★ " if h.get("main") else "   ") + h["name"])
            if sel is not None and 0 <= sel < len(heroes):
                lb.selection_set(sel)
                cur["i"] = sel

        def pick(ev=None):
            ix = lb.curselection()
            if ix:
                cur["i"] = ix[0]
                fill(heroes[ix[0]])

        lb.bind("<<ListboxSelect>>", pick)

        def new():
            cur["i"] = None
            lb.selection_clear(0, "end")
            fill({"name": ""})

        def save():
            d = draft()
            if not v_name.get().strip():
                messagebox.showinfo("Герой", "Введите имя героя.", parent=dlg)
                return
            nm = d["name"].lower()
            if nm in ("hero", "old", "kid", "woman", "dark"):
                messagebox.showinfo("Герой", "Это имя занято стандартным персонажем, возьмите другое.", parent=dlg)
                return
            if d["main"]:
                for h in heroes:
                    h["main"] = False
            if cur["i"] is None:
                heroes.append(d)
                cur["i"] = len(heroes) - 1
            else:
                heroes[cur["i"]] = d
            save_heroes(heroes)
            reload(cur["i"])
            self.info_preview()

        def delete():
            if cur["i"] is None:
                return
            if messagebox.askyesno("Герой", f"Удалить героя «{heroes[cur['i']]['name']}»?", parent=dlg):
                heroes.pop(cur["i"])
                save_heroes(heroes)
                cur["i"] = None
                reload()
                fill({"name": ""})
                self.info_preview()

        bt = tk.Frame(box, bg=CARD)
        bt.pack(fill="x", pady=(px(14), 0))
        RBtn(bt, "Новый герой", new, variant="secondary", height=36, pad=14).pack(side="left")
        RBtn(bt, "Сохранить героя", save, variant="primary", height=36, pad=14).pack(side="left", padx=px(8))
        RBtn(bt, "Удалить", delete, variant="danger", height=36, pad=14).pack(side="left")
        RBtn(bt, "Закрыть", dlg.destroy, variant="ghost", height=36, pad=14).pack(side="right")
        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        reload(0 if heroes else None)
        if heroes:
            fill(heroes[0])
        else:
            fill({"name": ""})
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx() + px(120)}+{self.winfo_rooty() + px(60)}")

    def info_open_folder(self):
        if self.info_folder:
            open_path(self.info_folder)

    def build_shorts_page(self, page):
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        sf = ScrollFrame(page)
        sf.grid(row=0, column=0, sticky="nsew", padx=px(24), pady=(px(24), px(14)))
        c = card(sf.inner)
        c.pack(fill="x")
        i = tk.Frame(c, bg=CARD)
        i.pack(fill="x", padx=px(24), pady=px(20))
        self.sh_n = tk.IntVar(value=4)
        self.sh_len = tk.StringVar(value="40")
        self.sh_items = []
        lbl(i, "Shorts из готового видео", FN.h2).pack(anchor="w")
        lbl(i, "Claude находит в вашем ролике 3-5 самых цепляющих моментов по 30-50 секунд. "
               "Каждый собирается в формате 9:16 с крупными субтитрами и хуком на экране в "
               "первые секунды. Нужен открытый проект с картинками (вкладки 2-3).",
            FN.small, MUTED, wraplength=px(900), justify="left").pack(anchor="w", pady=(px(2), px(12)))
        row = tk.Frame(i, bg=CARD)
        row.pack(fill="x")
        lbl(row, "Сколько Shorts", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        Stepper(row, self.sh_n, 1, 6).pack(side="left")
        lbl(row, "Длина", FN.small, MUTED).pack(side="left", padx=(px(18), px(8)))
        Segmented(row, ["30", "40", "50"], self.sh_len,
                  {"30": "30 с", "40": "40 с", "50": "50 с"}).pack(side="left")
        self.sh_find = RBtn(row, "Найти лучшие моменты", self.find_shorts, variant="primary",
                            height=40, pad=22)
        self.sh_find.pack(side="right")
        self.sh_list = tk.Listbox(i, height=6, bg="#1A1A1F", fg=TEXT, bd=0, highlightthickness=1,
                                  highlightbackground=BORDER, font=FN.base, selectmode="browse",
                                  activestyle="none", selectbackground=ACCENT,
                                  selectforeground=ON_ACCENT)
        self.sh_list.pack(fill="x", pady=(px(14), 0))
        self.sh_list.bind("<<ListboxSelect>>", lambda e: self.sh_show())
        self.sh_info = lbl(i, "", FN.small, GOLD_TXT, wraplength=px(900), justify="left")
        self.sh_info.pack(anchor="w", pady=(px(8), 0))
        lbl(i, "Название Shorts", FN.small, MUTED).pack(anchor="w", pady=(px(8), px(4)))
        self.sh_title = make_entry(i)
        self.sh_title.pack(fill="x", ipady=px(6))
        lbl(i, "Хук на экране (первые 2-3 секунды)", FN.small, MUTED).pack(
            anchor="w", pady=(px(8), px(4)))
        self.sh_hook = make_entry(i)
        self.sh_hook.pack(fill="x", ipady=px(6))
        bt = tk.Frame(i, bg=CARD)
        bt.pack(fill="x", pady=(px(14), 0))
        self.sh_one = RBtn(bt, "Собрать выбранный", lambda: self.make_shorts(False),
                           variant="primary", height=40, pad=20)
        self.sh_one.pack(side="left")
        self.sh_all = RBtn(bt, "Собрать все", lambda: self.make_shorts(True),
                           variant="secondary", height=40, pad=20)
        self.sh_all.pack(side="left", padx=(px(8), 0))
        RBtn(bt, "Открыть папку Shorts", self.open_shorts_folder, variant="ghost", height=40,
             pad=16).pack(side="right")
        self.sh_res = lbl(i, "", FN.small, GOOD, wraplength=px(900), justify="left")
        self.sh_res.pack(anchor="w", pady=(px(10), 0))

    def sh_commit(self):
        ix = self.sh_list.curselection()
        if ix and ix[0] < len(self.sh_items):
            it = self.sh_items[ix[0]]
            it["title"], it["hook"] = self.sh_title.get().strip(), self.sh_hook.get().strip()

    def sh_refresh(self, sel=0):
        self.sh_list.delete(0, "end")
        for k, it in enumerate(self.sh_items, 1):
            mark = "✓ " if it.get("file") else ""
            self.sh_list.insert("end", f"{mark}{k}. сцены {it['start'] + 1}-{it['end'] + 1} "
                                       f"({it['sec']:.0f} с)  {it['title']}")
        if self.sh_items:
            self.sh_list.selection_set(min(sel, len(self.sh_items) - 1))
            self.sh_show()

    def sh_show(self):
        ix = self.sh_list.curselection()
        if not ix or ix[0] >= len(self.sh_items):
            return
        it = self.sh_items[ix[0]]
        self.sh_title.delete(0, "end")
        self.sh_title.insert(0, it["title"])
        self.sh_hook.delete(0, "end")
        self.sh_hook.insert(0, it["hook"])
        self.sh_info.configure(text=it.get("why", ""))

    def find_shorts(self):
        if not self.need_project():
            return
        akey = self.akey.get().strip()
        if not akey:
            messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API» "
                                           "(кнопка вверху).")
            self.show_settings()
            return
        self.apply_fields()
        proj, folder = self.proj, self.folder
        n, target = int(self.sh_n.get()), int(self.sh_len.get())
        lang_name = LANGS.get(proj.get("lang"), LANGS["Английский (США)"])[0]
        self.sh_info.configure(text="Claude смотрит ролик…")

        def work():
            return pick_shorts(akey, proj, folder, n, target, lang_name)

        def done(r):
            self.refresh_costs()
            self.sh_items = r
            self.sh_refresh(0)
            self.sh_info.configure(text=(f"Найдено моментов: {len(r)}. Поправьте название и хук "
                                         "и соберите." if r else "Моменты не найдены."))
        self.bg(work, done, self.sh_find)

    def make_shorts(self, everything):
        if not self.need_project() or not self.sh_items:
            messagebox.showinfo("Shorts", "Сначала нажмите «Найти лучшие моменты».")
            return
        self.sh_commit()
        folder, proj = self.folder, self.proj
        st = self.current_settings()
        okey, voice = self.okey.get().strip(), self.voice_value()
        ix = self.sh_list.curselection()
        todo = list(range(len(self.sh_items))) if everything else [ix[0] if ix else 0]
        items = self.sh_items
        (folder / "shorts").mkdir(exist_ok=True)

        def work():
            cast = migrate_cast(proj)
            for k in todo:
                it = items[k]
                for sc in proj["scenes"][it["start"]:it["end"] + 1]:
                    aud = folder / "scenes" / f"{sc['id']}.mp3"
                    if sc["narration"].strip() and (sc.get("audio_dirty") or not aud.exists()):
                        make_scene_voice(sc["narration"], sc.get("voice") or voice, cast, aud, okey,
                                         self.log, tune_str(sc))
                        sc["audio_dirty"] = False
                out = folder / "shorts" / f"short_{k + 1}.mp4"
                self.log(f"Собираю Shorts {k + 1}…")
                render_short(folder, proj, it["start"], it["end"], it["hook"], st, out, self.log,
                             tag=str(k + 1))
                it["file"] = str(out)
            (folder / "shorts" / "shorts.txt").write_text(shorts_text(proj, items),
                                                          encoding="utf-8")
            save_project(folder, proj)

        def done(_):
            self.sh_refresh(todo[0])
            self.sh_res.configure(text=f"Готово: {len(todo)} шт. в папке Shorts. Названия и "
                                       "описания в файле shorts.txt.")
            self.log("ГОТОВО: Shorts собраны")
            open_path(folder / "shorts")
        self.bg(work, done, self.sh_one)

    def open_shorts_folder(self):
        if self.folder:
            (self.folder / "shorts").mkdir(exist_ok=True)
            open_path(self.folder / "shorts")

    # ---- общие мелочи для новых вкладок
    def copy_text(self, text, what=""):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.write_log(f"Скопировано: {what}" if what else "Скопировано")

    @staticmethod
    def set_text(widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)

    def page_scroll(self, page):
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        sf = ScrollFrame(page)
        sf.grid(row=0, column=0, sticky="nsew", padx=px(24), pady=(px(24), px(14)))
        return sf.inner

    def section(self, parent, title, sub=""):
        c = card(parent)
        c.pack(fill="x", pady=(0, px(16)))
        i = tk.Frame(c, bg=CARD)
        i.pack(fill="x", padx=px(24), pady=px(18))
        lbl(i, title, FN.h2).pack(anchor="w")
        if sub:
            lbl(i, sub, FN.small, MUTED, wraplength=px(900), justify="left").pack(
                anchor="w", pady=(px(2), px(10)))
        return i

    # ---- вкладка «Загрузка»
    def build_upload_page(self, page):
        inner = self.page_scroll(page)
        # 1. полуавтомат
        i = self.section(inner, "1. Полуавтомат: открыть YouTube и скопировать тексты",
                         "Самый надёжный способ. Нажмите «Открыть», перетащите видео в окно "
                         "YouTube, затем вставляйте тексты кнопками «Скопировать».")
        row = tk.Frame(i, bg=CARD)
        row.pack(fill="x")
        RBtn(row, "Открыть загрузку YouTube Studio", lambda: webbrowser.open(
            "https://studio.youtube.com/"), variant="primary", height=40, pad=20).pack(side="left")
        RBtn(row, "Открыть папку проекта", lambda: self.folder and open_path(self.folder),
             variant="ghost", height=40, pad=16).pack(side="left", padx=(px(8), 0))
        row = tk.Frame(i, bg=CARD)
        row.pack(fill="x", pady=(px(10), 0))
        for text, fn in (("Скопировать название", lambda: self.copy_pub("title")),
                         ("Скопировать описание", lambda: self.copy_pub("desc")),
                         ("Скопировать теги", lambda: self.copy_pub("tags")),
                         ("Скопировать главы", lambda: self.copy_pub("chapters"))):
            RBtn(row, text, fn, variant="secondary", height=36, pad=14).pack(
                side="left", padx=(0, px(8)))
        # 2. папка
        i = self.section(inner, "2. Папка «Готово к загрузке»",
                         "Для каждого видео: ролик, обложка, youtube.txt (название, описание, "
                         "теги, главы), субтитры и Shorts, если они собраны.")
        row = tk.Frame(i, bg=CARD)
        row.pack(fill="x")
        self.up_ready = RBtn(row, "Собрать папку для этого видео", self.make_ready,
                             variant="primary", height=40, pad=20)
        self.up_ready.pack(side="left")
        RBtn(row, "Открыть «Готово к загрузке»", lambda: (
            (OUT_ROOT / READY_ROOT_NAME).mkdir(parents=True, exist_ok=True),
            open_path(OUT_ROOT / READY_ROOT_NAME)), variant="ghost", height=40, pad=16).pack(
            side="left", padx=(px(8), 0))
        # 3. автозагрузка
        i = self.section(inner, "3. Полная автозагрузка через YouTube API",
                         "Один раз подключаете свой Google-аккаунт, дальше видео уходит само. "
                         "Важно: у нового проекта Google, пока он не прошёл проверку, загрузки "
                         "через API могут оставаться приватными (поменять доступ можно вручную в "
                         "Studio). Обложка принимается только на подтверждённом канале. "
                         "Суточная квота API ограничена (около 6 загрузок в день на проект).")
        row = tk.Frame(i, bg=CARD)
        row.pack(fill="x")
        RBtn(row, "Как получить client_secret.json", self.yt_help, variant="ghost", height=36,
             pad=14).pack(side="left")
        RBtn(row, "Выбрать client_secret.json", self.yt_pick_client, variant="secondary",
             height=36, pad=14).pack(side="left", padx=(px(8), 0))
        self.yt_login_btn = RBtn(row, "Войти в YouTube", self.yt_do_login, variant="secondary",
                                 height=36, pad=14)
        self.yt_login_btn.pack(side="left", padx=(px(8), 0))
        self.yt_state = lbl(i, "", FN.small, GOLD_TXT)
        self.yt_state.pack(anchor="w", pady=(px(8), 0))
        row = tk.Frame(i, bg=CARD)
        row.pack(fill="x", pady=(px(8), 0))
        lbl(row, "Доступ", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        self.yt_priv = tk.StringVar(value=list(YT_PRIVACY)[0])
        self.combo(row, list(YT_PRIVACY), self.yt_priv, 22).pack(side="left")
        lbl(row, "Выход по времени (необяз.)  ГГГГ-ММ-ДД ЧЧ:ММ", FN.small, MUTED).pack(
            side="left", padx=(px(18), px(8)))
        self.yt_when = make_entry(row)
        self.yt_when.configure(width=18)
        self.yt_when.pack(side="left", ipady=px(4))
        self.yt_up = RBtn(i, "Загрузить текущее видео на YouTube", self.yt_do_upload,
                          variant="primary", height=40, pad=20)
        self.yt_up.pack(anchor="w", pady=(px(12), 0))
        self.yt_link = lbl(i, "", FN.small, GOOD)
        self.yt_link.pack(anchor="w", pady=(px(6), 0))
        self.yt_refresh()
        # 4. анализ
        i = self.section(inner, "4. Анализ вашего видео после выхода",
                         "Вставьте ссылку на своё видео: программа сравнит просмотры с другими "
                         "видео канала (если доступны) и подскажет, что поменять в названии, "
                         "обложке, хуке и следующем ролике.")
        self.an_url = make_entry(i)
        self.an_url.pack(fill="x", ipady=px(6))
        self.an_btn = RBtn(i, "Разобрать видео", self.do_analyze, variant="primary", height=40,
                           pad=20)
        self.an_btn.pack(anchor="w", pady=(px(10), px(8)))
        self.an_out = make_text(i, 14)
        self.an_out.pack(fill="x")

    def copy_pub(self, what):
        if not self.need_project():
            return
        self.apply_fields()
        pr = self.proj
        if what == "title":
            self.copy_text(pr.get("title", ""), "название")
        elif what == "desc":
            self.copy_text(youtube_description(pr), "описание")
        elif what == "tags":
            self.copy_text(", ".join(pr.get("tags") or []), "теги")
        else:
            self.copy_text("\n".join(f"{t} {n}" for t, n in make_chapters(pr)), "главы")

    def make_ready(self):
        if not self.need_project():
            return
        self.apply_fields()
        folder, proj = self.folder, self.proj
        self.bg(lambda: export_ready(folder, proj, self.log), lambda d: open_path(d), self.up_ready)

    def yt_refresh(self):
        have = yt_client_file().exists()
        self.yt_state.configure(
            text=("Подключено к YouTube." if yt_connected() else
                  "Файл ключей выбран, нажмите «Войти в YouTube»." if have else
                  "Не подключено. Нужен файл client_secret.json."))

    def yt_help(self):
        messagebox.showinfo(
            "client_secret.json",
            "1) Откройте console.cloud.google.com и создайте проект.\n"
            "2) «APIs & Services» > Library > включите «YouTube Data API v3».\n"
            "3) «OAuth consent screen»: тип External, добавьте свою почту в Test users.\n"
            "4) «Credentials» > Create credentials > OAuth client ID > тип «Desktop app».\n"
            "5) Скачайте JSON и выберите его кнопкой «Выбрать client_secret.json».\n\n"
            "Пока проект в тестовом режиме, вход действует ограниченное время и загрузки "
            "могут быть приватными. Это ограничение Google, не программы.")
        webbrowser.open("https://console.cloud.google.com/apis/library/youtube.googleapis.com")

    def yt_pick_client(self):
        f = filedialog.askopenfilename(title="client_secret.json",
                                       filetypes=[("JSON", "*.json"), ("Все", "*.*")])
        if f:
            OUT_ROOT.mkdir(parents=True, exist_ok=True)
            shutil.copy(f, yt_client_file())
            self.yt_refresh()

    def yt_do_login(self):
        if not yt_client_file().exists():
            self.yt_pick_client()
            if not yt_client_file().exists():
                return
        self.bg(lambda: yt_login(self.log), lambda _: self.yt_refresh(), self.yt_login_btn)

    def yt_do_upload(self):
        if not self.need_project():
            return
        if not yt_connected():
            messagebox.showinfo("YouTube", "Сначала подключите аккаунт: выберите client_secret.json "
                                           "и нажмите «Войти в YouTube».")
            return
        self.apply_fields()
        folder, proj = self.folder, self.proj
        priv = YT_PRIVACY.get(self.yt_priv.get(), "private")
        when = self.yt_when.get().strip()
        pub = None
        if when:
            try:
                dt = datetime.datetime.strptime(when, "%Y-%m-%d %H:%M").astimezone()
                pub = dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            except ValueError:
                messagebox.showerror("Ошибка", "Время в формате ГГГГ-ММ-ДД ЧЧ:ММ, например 2026-10-20 18:00")
                return
        self.bg(lambda: upload_project(folder, proj, priv, pub, self.log),
                lambda link: (self.yt_link.configure(text=f"Загружено: {link}"),
                              self.copy_text(link, "ссылка на видео")), self.yt_up)

    def do_analyze(self):
        akey = self.akey.get().strip()
        url = self.an_url.get().strip()
        if not akey:
            messagebox.showerror("Ошибка", "Нужен ключ Anthropic (кнопка «Ключи API»).")
            return
        if not youtube_id(url):
            messagebox.showerror("Ошибка", "Вставьте ссылку на видео YouTube.")
            return
        self.bg(lambda: analyze_my_video(akey, url, "Russian"),
                lambda t: (self.set_text(self.an_out, t), self.refresh_costs()), self.an_btn)

    # ---- вкладка «Канал с нуля»
    def build_channel_page(self, page):
        inner = self.page_scroll(page)
        i = self.section(inner, "Запуск канала с нуля",
                         "Опишите нишу: Claude предложит название, описание канала, ключевые "
                         "слова, 10 первых видео, расписание и путь к монетизации. Аватар и "
                         "баннер рисуются сразу в нужных размерах.")
        lbl(i, "Ниша / тема канала", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        self.ch_niche = make_entry(i)
        self.ch_niche.pack(fill="x", ipady=px(6))
        lbl(i, "Для кого (необязательно)", FN.small, MUTED).pack(anchor="w", pady=(px(8), px(4)))
        self.ch_aud = make_entry(i)
        self.ch_aud.pack(fill="x", ipady=px(6))
        self.ch_plan = {}
        row = tk.Frame(i, bg=CARD)
        row.pack(fill="x", pady=(px(12), 0))
        self.ch_btn = RBtn(row, "Составить план канала", self.do_channel, variant="primary",
                           height=40, pad=20)
        self.ch_btn.pack(side="left")
        self.ch_art_btn = RBtn(row, "Нарисовать аватар и баннер", self.do_channel_art,
                               variant="secondary", height=40, pad=20)
        self.ch_art_btn.pack(side="left", padx=(px(8), 0))
        RBtn(row, "Открыть папку канала", lambda: (
            (OUT_ROOT / "channel").mkdir(parents=True, exist_ok=True),
            open_path(OUT_ROOT / "channel")), variant="ghost", height=40, pad=16).pack(
            side="right")
        self.ch_out = make_text(i, 22)
        self.ch_out.pack(fill="x", pady=(px(12), 0))
        row = tk.Frame(i, bg=CARD)
        row.pack(fill="x", pady=(px(10), 0))
        RBtn(row, "Скопировать описание канала", lambda: self.copy_text(
            self.ch_plan.get("about", ""), "описание канала"), variant="secondary", height=36,
            pad=14).pack(side="left")
        RBtn(row, "Первые 10 видео в расписание", self.ch_to_schedule, variant="secondary",
             height=36, pad=14).pack(side="left", padx=(px(8), 0))
        self.ch_art_lbl = lbl(i, "", FN.small, GOOD, wraplength=px(900), justify="left")
        self.ch_art_lbl.pack(anchor="w", pady=(px(8), 0))
        try:
            pj = json.loads((OUT_ROOT / "channel" / "channel_plan.json").read_text(encoding="utf-8"))
            self.ch_plan = pj
            self.set_text(self.ch_out, channel_text(pj))
        except Exception:
            pass

    def do_channel(self):
        akey = self.akey.get().strip()
        niche = self.ch_niche.get().strip()
        if not akey or not niche:
            messagebox.showerror("Ошибка", "Нужны ключ Anthropic и описание ниши.")
            return
        aud = self.ch_aud.get().strip()
        lang_name = LANGS.get(self.lang_var.get(), LANGS["Английский (США)"])[0]

        def work():
            plan = channel_plan(akey, niche, aud, lang_name)
            d = OUT_ROOT / "channel"
            d.mkdir(parents=True, exist_ok=True)
            (d / "channel_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1),
                                                 encoding="utf-8")
            (d / "channel_plan.txt").write_text(channel_text(plan), encoding="utf-8")
            return plan

        def done(plan):
            self.ch_plan = plan
            self.set_text(self.ch_out, channel_text(plan))
            self.refresh_costs()
        self.bg(work, done, self.ch_btn)

    def do_channel_art(self):
        if not self.ch_plan:
            messagebox.showinfo("Канал", "Сначала составьте план канала.")
            return
        if not self.keys_ok():
            return
        okey, plan = self.okey.get().strip(), self.ch_plan
        self.bg(lambda: channel_art(okey, plan, OUT_ROOT / "channel", self.log),
                lambda r: (self.ch_art_lbl.configure(
                    text="Готово: avatar.png (800x800) и banner.png (2560x1440) в папке канала. "
                         "Важное на баннере в центре: на телефоне видна только середина."),
                           open_path(OUT_ROOT / "channel"), self.refresh_costs()),
                self.ch_art_btn)

    def ch_to_schedule(self):
        vids = self.ch_plan.get("videos") or []
        if not vids:
            messagebox.showinfo("Канал", "Сначала составьте план канала.")
            return
        items = sched_load()
        day = datetime.date.today() + datetime.timedelta(days=1)
        for v in vids:
            items.append({"id": uuid.uuid4().hex[:8],
                          "when": datetime.datetime.combine(day, datetime.time(18, 0)).isoformat(),
                          "topic": f"{v.get('title', '')}. {v.get('idea', '')}",
                          "script": False, "upload": False, "status": "ждёт"})
            day += datetime.timedelta(days=2)
        sched_save(items)
        self.sc_refresh()
        messagebox.showinfo("Расписание", "10 видео добавлены в расписание (каждые 2 дня в 18:00). "
                                          "Время можно поменять на вкладке «Расписание».")

    # ---- вкладка «Расписание»
    def build_schedule_page(self, page):
        inner = self.page_scroll(page)
        i = self.section(inner, "Расписание: видео готовится само",
                         "Добавьте тему или готовый сценарий и время. В это время программа "
                         "сама напишет/озвучит, нарисует и соберёт видео и положит его в папку "
                         "«Готово к загрузке». Работает, пока программа открыта и компьютер не "
                         "спит. Если время прошло, пока программа была закрыта, видео соберётся "
                         "при следующем запуске.")
        row = tk.Frame(i, bg=CARD)
        row.pack(fill="x")
        lbl(row, "Дата", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
        self.sc_date = make_entry(row)
        self.sc_date.configure(width=12)
        self.sc_date.insert(0, (datetime.date.today() + datetime.timedelta(days=1)).isoformat())
        self.sc_date.pack(side="left", ipady=px(4))
        lbl(row, "Время", FN.small, MUTED).pack(side="left", padx=(px(14), px(6)))
        self.sc_time = make_entry(row)
        self.sc_time.configure(width=7)
        self.sc_time.insert(0, "18:00")
        self.sc_time.pack(side="left", ipady=px(4))
        self.sc_is_script = tk.BooleanVar(value=False)
        self.sc_upload = tk.BooleanVar(value=False)
        row2 = tk.Frame(i, bg=CARD)
        row2.pack(fill="x", pady=(px(8), 0))
        tk.Checkbutton(row2, text="Это готовый сценарий (озвучить дословно)",
                       variable=self.sc_is_script, bg=CARD, fg=TEXT, selectcolor=FIELD,
                       activebackground=CARD, activeforeground=TEXT, font=FN.small).pack(
            side="left")
        tk.Checkbutton(row2, text="Потом загрузить на YouTube (приватно, если подключено)",
                       variable=self.sc_upload, bg=CARD, fg=TEXT, selectcolor=FIELD,
                       activebackground=CARD, activeforeground=TEXT, font=FN.small).pack(
            side="left", padx=(px(16), 0))
        lbl(i, "Тема видео или полный текст сценария", FN.small, MUTED).pack(
            anchor="w", pady=(px(10), px(4)))
        self.sc_text = make_text(i, 7)
        self.sc_text.pack(fill="x")
        row = tk.Frame(i, bg=CARD)
        row.pack(fill="x", pady=(px(10), 0))
        RBtn(row, "Добавить в расписание", self.sc_add, variant="primary", height=40,
             pad=20).pack(side="left")
        RBtn(row, "Удалить выбранное", self.sc_del, variant="ghost", height=40, pad=16).pack(
            side="left", padx=(px(8), 0))
        self.sc_now_btn = RBtn(row, "Выполнить выбранное сейчас", self.sc_now, variant="secondary",
                               height=40, pad=18)
        self.sc_now_btn.pack(side="right")
        self.sc_list = tk.Listbox(i, height=10, bg="#1A1A1F", fg=TEXT, bd=0, highlightthickness=1,
                                  highlightbackground=BORDER, font=FN.base, activestyle="none",
                                  selectbackground=ACCENT, selectforeground=ON_ACCENT)
        self.sc_list.pack(fill="x", pady=(px(12), 0))
        self.sc_rows = []
        self.sc_refresh()

    def sc_refresh(self):
        try:
            self.sc_list.delete(0, "end")
        except tk.TclError:
            return
        self.sc_rows = sorted(sched_load(), key=lambda x: x.get("when", ""))
        for it in self.sc_rows:
            when = it.get("when", "")[:16].replace("T", " ")
            kind = "сценарий" if it.get("script") else "тема"
            self.sc_list.insert("end", f"{when}   [{it.get('status')}]   {kind}: "
                                       f"{it['topic'].replace(chr(10), ' ')[:70]}")

    def sc_add(self):
        text = self.sc_text.get("1.0", "end").strip()
        try:
            when = datetime.datetime.strptime(self.sc_date.get().strip() + " " +
                                              self.sc_time.get().strip(), "%Y-%m-%d %H:%M")
        except ValueError:
            messagebox.showerror("Ошибка", "Дата: ГГГГ-ММ-ДД, время: ЧЧ:ММ (например 2026-10-20 и 18:00).")
            return
        if not text:
            messagebox.showerror("Ошибка", "Впишите тему или сценарий.")
            return
        items = sched_load()
        items.append({"id": uuid.uuid4().hex[:8], "when": when.isoformat(), "topic": text,
                      "script": bool(self.sc_is_script.get()),
                      "upload": bool(self.sc_upload.get()), "status": "ждёт"})
        sched_save(items)
        self.sc_text.delete("1.0", "end")
        self.sc_refresh()

    def sc_selected(self):
        ix = self.sc_list.curselection()
        return self.sc_rows[ix[0]] if ix and ix[0] < len(self.sc_rows) else None

    def sc_del(self):
        it = self.sc_selected()
        if it:
            sched_save([x for x in sched_load() if x["id"] != it["id"]])
            self.sc_refresh()

    def sc_now(self):
        it = self.sc_selected()
        if it:
            self.sc_run(it["id"])

    def sched_tick(self):
        try:
            if not self.sched_running and self.busy == 0:
                it = sched_due(sched_load())
                if it:
                    self.sc_run(it["id"])
        except Exception as e:
            self.write_log(f"Расписание: {e}")
        self.after(30000, self.sched_tick)

    def sc_run(self, sid):
        items = sched_load()
        it = next((x for x in items if x["id"] == sid), None)
        if not it or self.sched_running:
            return
        akey, okey = self.akey.get().strip(), self.okey.get().strip()
        if not (akey and okey):
            self.write_log("Расписание: вставьте оба ключа API, видео ждёт.")
            return
        lic, _, left = lic_status()
        if not (lic or left > 0):
            self.write_log("Расписание: пробные видео закончились.")
            return
        P = {"n": int(self.n_var.get()), "voice": self.voice_value(), "akey": akey, "okey": okey,
             "lang": self.lang_var.get(), "style": self.style_value(), "tone": self.tone,
             "pace": self.pace_var.get(), "st": self.current_settings()}
        CUR["fkey"] = self.fkey.get().strip()
        it["status"] = "готовится"
        sched_save(items)
        self.sc_refresh()
        self.sched_running = True
        self.write_log(f"Расписание: готовлю видео «{it['topic'][:50]}»")

        def work():
            try:
                return sched_job(it, P, self.log)
            except Exception as e:
                return e

        def finish(ok, info):
            self.sched_running = False
            cur = sched_load()
            for x in cur:
                if x["id"] == sid:
                    x["status"] = "готово" if ok else "ошибка"
                    x["result"] = info
            sched_save(cur)
            self.sc_refresh()

        def done(res):
            self.refresh_costs()
            if isinstance(res, Exception):
                finish(False, str(res)[:200])
                self.write_log(f"ОШИБКА расписания: {res}")
                h = error_hint(res)
                if h:
                    self.write_log(h)
                return
            if not lic_status()[0]:
                trial_use()
            self.refresh_license()
            finish(True, " ".join(x for x in res if x))
            self.write_log(f"Расписание: готово, папка {res[0]}")

        def go():
            self.q.put(("done", done, work(), None, None))
        self.busy += 1
        self.set_status("Расписание…", ACCENT_H)
        self.bar.start()
        threading.Thread(target=go, daemon=True).start()

    # ---- вкладка «Создание»
    def build_create(self, page):
        page.columnconfigure(0, weight=3, uniform="c")
        page.columnconfigure(1, weight=2, uniform="c")
        page.rowconfigure(0, weight=1)
        pad, gap = px(24), px(10)

        sc = card(page)
        sc.grid(row=0, column=0, sticky="nsew", padx=(pad, gap), pady=(pad, gap))
        sfm = ScrollFrame(sc, bg=CARD)
        sfm.pack(fill="both", expand=True, padx=px(6), pady=px(6))
        inner = tk.Frame(sfm.inner, bg=CARD)
        inner.pack(fill="both", expand=True, padx=px(18), pady=px(16))
        lbl(inner, "Ваша история", FN.h2).pack(anchor="w")
        lbl(inner, "Опишите идею. Claude напишет сценарий, ИИ нарисует каждую сцену "
                   "и озвучит её.", FN.small, MUTED).pack(anchor="w", pady=(px(2), px(14)))
        chips = tk.Frame(inner, bg=CARD)
        chips.pack(fill="x", pady=(0, px(10)))
        lbl(chips, "Идеи", FN.small, DIM).pack(side="left", padx=(0, px(10)))
        grid = Flow(chips)
        grid.pack(side="left", fill="x", expand=True)
        for name, text in IDEAS.items():
            grid.add(RBtn(grid, name, lambda t=text: self.set_topic(t), variant="chip",
                          height=28, pad=13, font=FN.small_b))
        self.topic = make_text(inner, 5)
        self.topic.pack(fill="both", expand=True)
        self.topic.insert("1.0", IDEAS["Криминал"])
        lbl(inner, "Идею лучше писать по-английски: так сценарий и картинки получаются точнее.",
            FN.tiny, DIM).pack(anchor="w", pady=(px(6), 0))

        lbl(inner, "Стиль картинок", FN.small, MUTED).pack(anchor="w", pady=(px(14), px(5)))
        ChipGrid(inner, list(STYLES), self.style_var, flow=True).pack(fill="x")
        sh = tk.Frame(inner, bg=CARD)
        sh.pack(fill="x", pady=(px(8), px(4)))
        lbl(sh, "Свой стиль", FN.small, MUTED).pack(side="left")
        lbl(sh, "   описание рисовки (English). Заполняется из Сценариста по ссылке на видео",
            FN.tiny, DIM).pack(side="left")
        self.custom_style = make_text(inner, 2)
        self.custom_style.pack(fill="x")
        self.custom_style.bind("<KeyRelease>", lambda e: self.on_custom_style())
        ctr = tk.Frame(inner, bg=CARD)
        ctr.pack(fill="x", pady=(px(8), 0))
        c1 = tk.Frame(ctr, bg=CARD)
        c1.pack(side="left")
        lbl(c1, "Количество сцен", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        Stepper(c1, self.n_var, 3, MAX_FRAMES_DYNAMIC).pack(anchor="w")
        c1b = tk.Frame(ctr, bg=CARD)
        c1b.pack(side="left", padx=px(18))
        lbl(c1b, "Язык видео", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        self.lang_cb = ttk.Combobox(c1b, values=list(LANGS), state="readonly", width=17,
                                    style="Dark.TCombobox", font=FN.base)
        self.lang_cb.set(self.lang_var.get())
        self.lang_cb.pack(anchor="w")
        self.lang_cb.bind("<<ComboboxSelected>>", lambda e: self.on_lang())
        c2 = tk.Frame(ctr, bg=CARD)
        c2.pack(side="left")
        lbl(c2, "Голос диктора", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        self.voice = ttk.Combobox(c2, values=list(voices_for(self.lang_var.get())),
                                  state="readonly", width=31, style="Dark.TCombobox",
                                  font=FN.base)
        self.voice.current(0)
        self.voice.pack(anchor="w")
        self.voice.bind("<<ComboboxSelected>>", lambda e: self.update_estimate())
        vb = tk.Frame(c2, bg=CARD)
        vb.pack(anchor="w", pady=(px(5), 0))
        self.listen_btn = RBtn(vb, "Слушать", self.listen_current, variant="secondary", height=30,
                               pad=12, font=FN.small_b, icon=None)
        self.listen_btn.pack(side="left")
        Tip(self.listen_btn, "Короткий пример выбранного голоса. Голоса Microsoft бесплатны")
        b = RBtn(vb, "Все голоса…", self.open_voices, variant="ghost", height=30, pad=10,
                 font=FN.small_b)
        b.pack(side="left", padx=(px(6), 0))
        Tip(b, "Список всех голосов языка: послушать и выбрать")
        pr = tk.Frame(inner, bg=CARD)
        pr.pack(fill="x", pady=(px(10), 0))
        lbl(pr, "Ритм кадров", FN.small, MUTED).pack(side="left", padx=(0, px(10)))
        Segmented(pr, ["calm", "dynamic", "action"], self.pace_var,
                  {"calm": "Спокойный", "dynamic": "Динамичный: кадр на фразу",
                   "action": "Экшен: 2-3 сек на кадр"}).pack(side="left")
        lbl(inner, "Динамичный: по одному кадру на каждую фразу. Экшен: ещё мельче, смена плана "
                   "каждые 2-3 секунды и в каждом кадре новое действие (Дэйл идёт, льёт воду, "
                   "в страхе оглядывается). Сколько кадров нужно, определяет текст.", FN.tiny, DIM,
            wraplength=px(640), justify="left").pack(anchor="w", pady=(px(4), 0))
        c3 = tk.Frame(inner, bg=CARD)
        c3.pack(fill="x", pady=(px(12), 0))
        lbl(c3, "Примерная стоимость API:", FN.small, MUTED).pack(side="left")
        self.est = lbl(c3, "", FN.h3, ACCENT)
        self.est.pack(side="left", padx=(px(8), 0))
        self.est_sub = lbl(c3, "", FN.tiny, DIM)
        self.est_sub.pack(side="left", padx=(px(10), 0))

        sc.grid_configure(columnspan=2, padx=(pad, pad))
        self.build_settings()
        self.sync_lumean()

        bar = tk.Frame(page, bg=BG)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=pad, pady=(0, px(14)))
        self.gen_btn = RBtn(bar, "Создать сцены", self.on_generate, variant="primary",
                            height=48, pad=36, font=FN.h3)
        self.gen_btn.pack(side="left")
        RBtn(bar, "Открыть проект…", self.on_open, variant="secondary",
             height=48, pad=24).pack(side="left", padx=px(10))
        RBtn(bar, "Пакет из идей…", self.show_batch, variant="secondary",
             height=48, pad=24).pack(side="left")
        RBtn(bar, "Сценарист…", self.show_writer, variant="secondary",
             height=48, pad=24).pack(side="left", padx=px(10))
        RBtn(bar, "Шаблоны…", self.show_templates, variant="secondary",
             height=48, pad=24).pack(side="left")
        self.tpl_lbl = lbl(bar, "", FN.small, GOLD_TXT)
        self.tpl_lbl.pack(side="right")

    def apply_claude_model(self, save=True):
        """Выбор модели Claude (Sonnet 5.5 / Opus 5.5) — для всех запросов программы."""
        global CLAUDE_MODEL, CLAUDE_IN_PER_TOKEN, CLAUDE_OUT_PER_TOKEN
        if not _CF:
            return
        name = _CF.MODELS.get(self.claude_model_var.get(), _CF.DEFAULT_MODEL)
        _CF.set_model(name)
        CLAUDE_IN_PER_TOKEN, CLAUDE_OUT_PER_TOKEN = _CF.prices()
        if save:
            save_app_settings(claude_model=name)
            try:
                self.log("Модель Claude: " + ("Opus 5.5 (умнее, дороже)" if "opus" in name else "Sonnet 5.5"))
            except Exception:
                pass

    def build_settings(self):
        """Окно «Ключи API и справка»: создаётся один раз и прячется, ключи живут в нём."""
        win = tk.Toplevel(self)
        win.withdraw()
        win.title("Ключи API")
        win.configure(bg=CARD)
        win.transient(self)
        win.protocol("WM_DELETE_WINDOW", self.close_settings)
        self.settings_win = win
        self.keep_keys = tk.BooleanVar(value=bool(app_settings().get("keep_keys", True)))
        self._saved_keys = load_keys() if self.keep_keys.get() else {}
        box = tk.Frame(win, bg=CARD)
        box.pack(fill="both", expand=True, padx=px(26), pady=px(22))
        lbl(box, "Подключения", FN.h2).pack(anchor="w")
        lbl(box, "Ключи хранятся только на этом компьютере.", FN.small, MUTED).pack(
            anchor="w", pady=(px(2), px(8)))
        kf = tk.Frame(box, bg=CARD)
        kf.pack(fill="x")
        self.akey = self.key_row(kf, "Ключ Anthropic  (Claude: сценарий)", "ANTHROPIC_API_KEY", "akey")
        mr = tk.Frame(kf, bg=CARD)
        mr.pack(fill="x", pady=(px(2), px(6)))
        lbl(mr, "Модель Claude:", FN.small, MUTED).pack(side="left")
        _labels = list(_CF.MODELS) if _CF else ["Claude Sonnet 5.5"]
        _cur = app_settings().get("claude_model", "claude-sonnet-5-5")
        self.claude_model_var = tk.StringVar(value=next((k for k, v in (_CF.MODELS.items() if _CF else []) if v == _cur), _labels[0]))
        _cb = ttk.Combobox(mr, values=_labels, textvariable=self.claude_model_var, state="readonly", width=52)
        _cb.pack(side="left", padx=(px(8), 0))
        _cb.bind("<<ComboboxSelected>>", lambda e: self.apply_claude_model(save=True))
        self.apply_claude_model(save=False)
        self.okey = self.key_row(kf, "Ключ OpenAI  (картинки)", "OPENAI_API_KEY", "okey")
        self.fkey = self.key_row(kf, "Ключ fal.ai  (оживление кадров, по желанию)", "FAL_KEY", "fkey")
        self.lkey = self.key_row(kf, "Ключ Lumean  (озвучка дикторов и героев, по желанию)", "LUMEAN_API_KEY", "lkey")
        self.ekey = self.key_row(kf, "Ключ ElevenLabs  (озвучка по API, ваши голоса по ID)", "ELEVENLABS_API_KEY", "ekey")
        lbl(kf, "Голоса ElevenLabs: по строке «Название = ID голоса» (ID копируется в ElevenLabs у голоса). Модель: eleven_multilingual_v2 или eleven_v3",
            FN.tiny, DIM, wraplength=px(520), justify="left").pack(anchor="w", pady=(px(4), px(2)))
        self.eleven_txt = make_text(kf, 3)
        self.eleven_txt.pack(fill="x")
        self.eleven_model = make_entry(kf)
        self.eleven_model.insert(0, app_settings().get("eleven_model", "eleven_multilingual_v2"))
        self.eleven_model.pack(fill="x", ipady=px(5), pady=(px(4), 0))
        self.eleven_info = lbl(kf, "", FN.tiny, DIM)
        self.eleven_info.pack(anchor="w", pady=(px(2), 0))
        self.eleven_txt.insert("1.0", app_settings().get("eleven_voices", ""))
        self.eleven_txt.bind("<KeyRelease>", lambda ev: self.sync_lumean(), add="+")
        self.eleven_model.bind("<KeyRelease>", lambda ev: self.sync_lumean(), add="+")
        self._eleven_sig = None
        self.gkey = self.key_row(kf, "Ключ Google AI Studio  (озвучка Gemini: 30 голосов, русский и казахский)", "GEMINI_API_KEY", "gkey")
        lbl(kf, "Голоса Lumean: по строке «Название = ID шаблона голоса» (ID берётся в вашем аккаунте Lumean)",
            FN.small, MUTED).pack(anchor="w", pady=(px(8), px(3)))
        self.lumean_txt = make_text(kf, 3)
        self.lumean_txt.pack(fill="x")
        self.lumean_info = lbl(kf, "", FN.tiny, DIM)
        self.lumean_info.pack(anchor="w", pady=(px(2), 0))
        self.lumean_txt.insert("1.0", app_settings().get("lumean_voices", ""))
        self.lumean_txt.bind("<KeyRelease>", lambda ev: self.sync_lumean(), add="+")
        self._lumean_sig = None
        lbl(box, "console.anthropic.com   ·   platform.openai.com   ·   fal.ai   ·   lumean.app/developers   ·   aistudio.google.com/apikey", FN.tiny,
            DIM).pack(anchor="w", pady=(px(4), px(8)))
        kr = tk.Frame(box, bg=CARD)
        kr.pack(fill="x", pady=(0, px(14)))
        Toggle(kr, self.keep_keys).pack(side="left")
        tx = tk.Frame(kr, bg=CARD)
        tx.pack(side="left", padx=(px(10), 0))
        lbl(tx, "Запоминать ключи на этом компьютере", FN.bold).pack(anchor="w")
        lbl(tx, "Не нужно вводить заново. На чужом компьютере выключите: ключи сотрутся.",
            FN.tiny, DIM).pack(anchor="w")
        self.keep_keys.trace_add("write", lambda *a: self.persist_keys())
        br = tk.Frame(box, bg=CARD)
        br.pack(fill="x", pady=(0, px(12)))
        tx_ = tk.Frame(br, bg=CARD)
        tx_.pack(side="left")
        lbl(tx_, "Предупреждать, если видео дороже, $", FN.bold).pack(anchor="w")
        lbl(tx_, "Перед запуском программа покажет цену и спросит. 0: не предупреждать.",
            FN.tiny, DIM).pack(anchor="w")
        self.budget_e = make_entry(br)
        self.budget_e.configure(width=7)
        self.budget_e.insert(0, f"{self.budget_limit():g}")
        self.budget_e.pack(side="right", ipady=px(5))

        def save_budget(ev=None):
            try:
                save_app_settings(budget_warn=max(float(self.budget_e.get().replace(",", ".")), 0.0))
            except ValueError:
                self.budget_e.delete(0, "end")
                self.budget_e.insert(0, f"{self.budget_limit():g}")
        self.budget_e.bind("<FocusOut>", save_budget)
        self.budget_e.bind("<Return>", save_budget)
        tk.Frame(box, bg=BORDER, height=1).pack(fill="x", pady=(0, px(12)))
        lbl(box, "Как это работает", FN.h2).pack(anchor="w", pady=(0, px(6)))
        steps = (("Сценарий", "Claude пишет историю и делит на сцены"),
                 ("Картинки и герой", "Герой не меняется, кадры в выбранном стиле"),
                 ("Озвучка", "Диктор на одном из 12 языков, голоса можно послушать"),
                 ("Выпуск", "Субтитры, музыка, обложка, MP4 и Shorts"))
        for i, (t, d) in enumerate(steps, 1):
            r = tk.Frame(box, bg=CARD)
            r.pack(fill="x", pady=px(4))
            dot = tk.Canvas(r, width=px(28), height=px(28), bg=CARD, highlightthickness=0)
            dot.pack(side="left", anchor="n")
            dot.create_oval(1, 1, px(27), px(27), fill=ACCENT_BG, outline=ACCENT)
            dot.create_text(px(14), px(14), text=str(i), fill=GOLD_TXT, font=FN.small_b)
            tx = tk.Frame(r, bg=CARD)
            tx.pack(side="left", padx=(px(12), 0), fill="x", expand=True)
            lbl(tx, t, FN.bold).pack(anchor="w")
            lbl(tx, d, FN.small, MUTED, wraplength=px(380), justify="left").pack(anchor="w")
        bt = tk.Frame(box, bg=CARD)
        bt.pack(fill="x", pady=(px(14), 0))
        self.diag_btn = RBtn(bt, "Проверить голос Microsoft", self.check_edge_voice,
                             variant="secondary", height=40, pad=18)
        self.diag_btn.pack(side="left")
        self.upd_btn = RBtn(bt, "Обновить голос Microsoft", self.update_edge_voice,
                            variant="ghost", height=40, pad=14)
        self.upd_btn.pack(side="left", padx=(px(8), 0))
        RBtn(bt, "Готово", self.close_settings, variant="primary", height=40, pad=26).pack(side="right")
        win.update_idletasks()

    def sync_lumean(self):
        """Передаёт ключ и голоса Lumean в программу и обновляет списки голосов во всех вкладках."""
        try:
            txt = self.lumean_txt.get("1.0", "end").strip()
            key = self.lkey.get().strip()
        except (tk.TclError, AttributeError):
            return
        bad = set_lumean(key, txt)
        try:
            et_ = self.eleven_txt.get("1.0", "end").strip()
            em_ = self.eleven_model.get().strip()
            eb_ = set_eleven(self.ekey.get().strip(), et_, em_)
            n_ = len(ELEVEN["voices"])
            self.eleven_info.configure(text=(f"Распознано голосов: {n_}" + (f". Не понята строк: {eb_} (нужен вид «Название = ID»)" if eb_ else "")
                                             if (n_ or eb_) else "Голосов пока нет"), fg=DIM)
            if (et_, em_) != getattr(self, "_eleven_sig", None):
                self._eleven_sig = (et_, em_)
                save_app_settings(eleven_voices=et_, eleven_model=em_)
                self.refresh_voice_lists()
        except (tk.TclError, AttributeError):
            pass
        try:
            GEMINI["key"] = (self.gkey.get() or "").strip()
        except (tk.TclError, AttributeError):
            pass
        try:
            n = len(LUMEAN["voices"])
            _u = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
            notu = [k for k, v in LUMEAN["voices"].items() if not _u.match(v)]
            if notu:
                self.lumean_info.configure(text="Lumean ждёт ID в виде UUID (8-4-4-4-12 символов). Не подходит: " + ", ".join(notu[:3]), fg=BAD)
                raise tk.TclError
            self.lumean_info.configure(text=(f"Распознано голосов: {n}" + (f". Не понята строк: {bad} (нужен вид «Название = ID»)" if bad else "")
                                             if (n or bad) else "Голосов пока нет"), fg=DIM)
        except (tk.TclError, AttributeError):
            pass
        sig = (txt,)
        if sig != getattr(self, "_lumean_sig", None):
            self._lumean_sig = sig
            save_app_settings(lumean_voices=txt)
            self.refresh_voice_lists()

    def refresh_voice_lists(self):
        for attr, lang_attr, extra in (("info_voice_cb", "info_lang", []), ("info_svoice_cb", "info_lang", ["Как у диктора"]),
                                       ("voice", "lang_var", []), ("c_voice", "lang_var", ["Как у диктора"])):
            cb = getattr(self, attr, None)
            lg = getattr(self, lang_attr, None)
            if cb is None or lg is None:
                continue
            try:
                cb.configure(values=extra + list(voices_for(lg.get())))
            except (tk.TclError, AttributeError):
                pass
        try:
            self.chars_refresh_voices()
        except (tk.TclError, AttributeError):
            pass

    def persist_keys(self):
        """Сохраняет (или стирает) ключи в зависимости от переключателя."""
        self.sync_lumean()
        try:
            keep = bool(self.keep_keys.get())
            save_app_settings(keep_keys=keep)
            if keep:
                save_keys({n: getattr(self, n).get() for n in KEY_NAMES if hasattr(self, n)})
            else:
                save_keys({})
        except (tk.TclError, AttributeError):
            pass

    def close_settings(self):
        self.persist_keys()
        self.settings_win.withdraw()

    def update_edge_voice(self):
        self.bg(update_edge_tts, lambda _: messagebox.showinfo(
            "Голос Microsoft", "Библиотека голоса обновлена. Закройте программу и откройте её "
                               "снова, затем нажмите «Проверить голос Microsoft»."), self.upd_btn)

    def check_edge_voice(self):
        """Пробная озвучка бесплатным голосом Microsoft: показывает точную причину сбоя."""
        OUT_ROOT.mkdir(parents=True, exist_ok=True)
        tmp = OUT_ROOT / "voice_check.mp3"

        def work():
            try:
                edge_say("Hello, this is a voice check.", "en-US-AriaNeural", tmp, None)
                return None
            except Exception as e:
                return f"{type(e).__name__}: {str(e)[:300]} (edge-tts {edge_version()})"

        def done(r):
            if r is None:
                messagebox.showinfo("Голос Microsoft", "Всё в порядке: голос Microsoft отвечает.")
            else:
                hint = error_hint(RuntimeError(r)) or ""
                messagebox.showerror("Голос Microsoft", f"Не отвечает.\n\nПричина: {r}\n\n"
                                     "Что проверить: дату и время на компьютере, VPN, антивирус "
                                     "(проверку HTTPS), обновление программы.\n" + hint)
        self.bg(work, done, self.diag_btn)

    def show_settings(self):
        win = self.settings_win
        win.deiconify()
        win.lift()
        win.update_idletasks()
        win.geometry(f"+{self.winfo_rootx() + px(260)}+{self.winfo_rooty() + px(70)}")

    def key_row(self, parent, title, env, name=""):
        lbl(parent, title, FN.small, MUTED).pack(anchor="w", pady=(px(6), px(4)))
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x")
        e = make_entry(row, show="•")
        e.insert(0, os.getenv(env, "") or self._saved_keys.get(name, ""))
        e.pack(side="left", fill="x", expand=True, ipady=px(8))
        e.bind("<KeyRelease>", lambda ev: self.persist_keys(), add="+")
        e.bind("<FocusOut>", lambda ev: self.persist_keys(), add="+")
        btn = RBtn(row, "Показать", None, variant="ghost", height=36, width=88, pad=0,
                   font=FN.small_b)

        def toggle():
            hidden = e.cget("show") != ""
            e.configure(show="" if hidden else "•")
            btn.configure(text="Скрыть" if hidden else "Показать")
        btn.configure(command=toggle)
        btn.pack(side="left", padx=(px(6), 0))
        return e

    def style_value(self):
        if self.style_var.get() == "Свой стиль":
            return self.custom_style.get("1.0", "end").strip() or None
        return STYLES.get(self.style_var.get())

    def on_custom_style(self):
        if self.custom_style.get("1.0", "end").strip():
            self.style_var.set("Свой стиль")

    def set_custom_style(self, text):
        self.custom_style.delete("1.0", "end")
        self.custom_style.insert("1.0", text)
        self.on_custom_style()

    def set_topic(self, text):
        self.topic.delete("1.0", "end")
        self.topic.insert("1.0", text)

    def update_estimate(self):
        try:
            n = int(self.n_var.get())
        except tk.TclError:
            n = 0
        prem = self.voice_value().startswith("openai:")
        self.est.configure(text=estimate_cost(n, prem, self.pace_var.get()))
        self.est_sub.configure(text=f"картинок: {n} + герой" + ("" if prem else ", озвучка бесплатна"))

    def sample_text(self, code=None):
        code = code or LANGS.get(self.lang_var.get(), LANGS["Английский (США)"])[1]
        return SAMPLE_TEXT.get(code, SAMPLE_TEXT["en"])

    def play_sample(self, voice, text, mood="", btn=None, on_done=None):
        """Делает пример голоса (бесплатно у Microsoft, у OpenAI копейки и один раз) и играет."""
        okey = self.okey.get().strip()
        if voice.startswith("openai:") and not okey:
            messagebox.showinfo("Голоса", "Для голосов OpenAI вставьте ключ OpenAI в окне «Ключи API».")
            self.show_settings()
            return
        if not hasattr(self, "_vaudio"):
            self._vaudio = AudioOut()
        self._vaudio.stop()
        self.set_status("Готовлю пример голоса…", ACCENT_H)

        def done(res):
            wav, cached = res
            self._vaudio.play(wav, 0.0, wav.parent)
            if on_done:
                on_done(cached)
        self.bg(lambda: voice_sample_wav(voice, text, okey, mood), done, btn)

    def listen_current(self):
        self.play_sample(self.voice_value(), self.sample_text(), btn=self.listen_btn)

    def open_voices(self):
        """Окно «Все голоса»: послушать любой голос своего языка на своём тексте и выбрать."""
        lang = self.lang_var.get()
        code = LANGS.get(lang, LANGS["Английский (США)"])[1]
        win = tk.Toplevel(self)
        win.title("Голоса")
        win.configure(bg=CARD)
        win.transient(self)
        win.geometry(f"{px(640)}x{px(620)}+{self.winfo_rootx() + px(240)}+{self.winfo_rooty() + px(50)}")
        box = tk.Frame(win, bg=CARD)
        box.pack(fill="both", expand=True, padx=px(22), pady=px(18))
        lbl(box, f"Голоса: {lang}", FN.h2).pack(anchor="w")
        lbl(box, "Голоса Microsoft бесплатны. Голоса OpenAI платные (около 0,2 цента за пример) и "
                 "запоминаются: повторное прослушивание бесплатно. Слушайте сколько угодно, и "
                 "только потом запускайте видео.", FN.small, MUTED, wraplength=px(580),
            justify="left").pack(anchor="w", pady=(px(2), px(8)))
        lbl(box, "Текст для примера", FN.small, MUTED).pack(anchor="w")
        tx = make_text(box, 3)
        tx.pack(fill="x")
        tx.insert("1.0", self.sample_text(code))
        row = tk.Frame(box, bg=CARD)
        row.pack(fill="x", pady=(px(6), px(6)))
        lbl(row, "Эмоция", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        mood = tk.StringVar(value="Обычный")
        ttk.Combobox(row, values=list(MOODS), textvariable=mood, state="readonly", width=12,
                     style="Dark.TCombobox", font=FN.base).pack(side="left")

        def from_project():
            sc = (self.proj or {}).get("scenes") or []
            t = plain_text(sc[0]["narration"], migrate_cast(self.proj)) if sc else ""
            if t:
                tx.delete("1.0", "end")
                tx.insert("1.0", t[:240])
        RBtn(row, "Взять из моего проекта", from_project, variant="ghost", height=30, pad=10,
             font=FN.small_b).pack(side="left", padx=(px(10), 0))
        cur = lbl(box, "", FN.small, GOLD_TXT)
        cur.pack(anchor="w", pady=(0, px(4)))

        def show_cur():
            cur.configure(text="Выбран: " + self.voice.get())
        show_cur()
        sf = ScrollFrame(box, bg=CARD)
        sf.pack(fill="both", expand=True)
        for name, val in voices_for(lang).items():
            r = tk.Frame(sf.inner, bg=CARD)
            r.pack(fill="x", pady=px(3), padx=(0, px(8)))
            paid = val.startswith("openai:")
            nm = lbl(r, name, FN.base)
            nm.pack(side="left")
            lbl(r, "платный" if paid else "бесплатно", FN.tiny, WARN if paid else GOOD).pack(
                side="left", padx=(px(8), 0))
            sel = RBtn(r, "Выбрать", None, variant="secondary", height=30, pad=12, font=FN.small_b)
            sel.pack(side="right")
            pl = RBtn(r, "", None, variant="ghost", height=30, width=38, pad=0, icon="play")
            pl.pack(side="right", padx=(0, px(6)))

            def choose(v=val):
                self.set_voice_value(v)
                self.update_estimate()
                show_cur()
            sel.configure(command=choose)
            pl.configure(command=lambda v=val, b=pl: self.play_sample(
                v, tx.get("1.0", "end").strip(), MOODS.get(mood.get(), ""), b))
        RBtn(box, "Готово", win.destroy, variant="primary", height=38, pad=24).pack(
            anchor="e", pady=(px(10), 0))
        win.bind("<Destroy>", lambda e: e.widget is win and hasattr(self, "_vaudio")
                 and self._vaudio.stop())

    def voice_value(self):
        return voices_for(self.lang_var.get()).get(self.voice.get(), "en-US-GuyNeural")

    def on_lang(self):
        self.lang_var.set(self.lang_cb.get())
        vals = list(voices_for(self.lang_var.get()))
        self.voice.configure(values=vals)
        self.voice.current(0)
        if hasattr(self, "voice_scene_cb"):
            self.voice_scene_cb.configure(values=["Как у диктора"] + vals)
            self.voice_scene.set("Как у диктора")
        self.update_estimate()

    def set_voice_value(self, value, lang=None):
        if lang in LANGS:
            self.lang_var.set(lang)
            self.lang_cb.set(lang)
            self.voice.configure(values=list(voices_for(lang)))
        for k, v in voices_for(self.lang_var.get()).items():
            if v == value:
                self.voice.set(k)
                break

    # ---- вкладка «Персонаж»
    GENDERS = {"Не указан": "", "Мужской": "male", "Женский": "female"}

    def build_character(self, page):
        page.columnconfigure(0, weight=2, uniform="h")
        page.columnconfigure(1, weight=3, uniform="h")
        page.rowconfigure(0, weight=1)
        pad, gap = px(24), px(10)
        self.csz = px(280)

        lc = card(page)
        lc.grid(row=0, column=0, sticky="nsew", padx=(pad, gap), pady=(pad, px(14)))
        li = tk.Frame(lc, bg=CARD)
        li.pack(fill="both", expand=True, padx=px(22), pady=px(20))
        lbl(li, "Герои", FN.h2).pack(anchor="w")
        lbl(li, "До пяти героев. Каждый рисуется по своему эталонному портрету.",
            FN.small, MUTED, wraplength=px(330), justify="left").pack(
            anchor="w", pady=(px(2), px(8)))
        self.hero_bar = tk.Frame(li, bg=CARD)
        self.hero_bar.pack(fill="x", pady=(0, px(10)))
        self.cprev = tk.Canvas(li, width=self.csz, height=self.csz, bg="#0A0A0B",
                               highlightthickness=1, highlightbackground=BORDER)
        self.cprev.pack()
        bt = tk.Frame(li, bg=CARD)
        bt.pack(fill="x", pady=(px(12), 0))
        self.cdraw_btn = RBtn(bt, "Нарисовать героя", self.draw_character, variant="primary",
                              height=38, pad=16)
        self.cdraw_btn.pack(side="left")
        RBtn(bt, "Свой образ…", self.upload_character, variant="secondary", height=38,
             pad=14).pack(side="left", padx=px(8))
        RBtn(bt, "Убрать", self.remove_character, variant="ghost", height=38,
             pad=10).pack(side="left")

        rc = card(page)
        rc.grid(row=0, column=1, sticky="nsew", padx=(gap, pad), pady=(pad, px(14)))
        ri = tk.Frame(rc, bg=CARD)
        ri.pack(fill="both", expand=True, padx=px(22), pady=px(20))
        top = tk.Frame(ri, bg=CARD)
        top.pack(fill="x")
        t = tk.Frame(top, bg=CARD)
        t.pack(side="left")
        lbl(t, "Герой в видео", FN.h2).pack(anchor="w")
        lbl(t, "Выключенный герой нигде не появляется", FN.small, MUTED).pack(anchor="w")
        Toggle(top, self.char_on).pack(side="right")
        tk.Frame(ri, bg=BORDER, height=1).pack(fill="x", pady=px(12))
        lbl(ri, "Имя героя (по нему пишутся реплики)", FN.small, MUTED).pack(
            anchor="w", pady=(0, px(4)))
        self.c_name = make_entry(ri)
        self.c_name.pack(fill="x", ipady=px(7))
        row = tk.Frame(ri, bg=CARD)
        row.pack(fill="x", pady=(px(10), 0))
        ga = tk.Frame(row, bg=CARD)
        ga.pack(side="left")
        lbl(ga, "Пол", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        self.c_gender = ttk.Combobox(ga, values=list(self.GENDERS), state="readonly", width=11,
                                     style="Dark.TCombobox", font=FN.base)
        self.c_gender.current(0)
        self.c_gender.pack(anchor="w")
        gb = tk.Frame(row, bg=CARD)
        gb.pack(side="left", padx=(px(12), 0))
        lbl(gb, "Голос героя в диалогах", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        self.c_voice = ttk.Combobox(gb, values=["Как у диктора"] + list(voices_for(self.lang_var.get())),
                                    state="readonly", width=30, style="Dark.TCombobox",
                                    font=FN.base)
        self.c_voice.current(0)
        self.c_voice.pack(anchor="w")
        for cb in (self.c_gender, self.c_voice):
            cb.bind("<<ComboboxSelected>>", lambda e: self.save_character())
        ph = tk.Frame(ri, bg=CARD)
        ph.pack(fill="x", pady=(px(12), px(4)))
        lbl(ph, "Внешность героя", FN.bold).pack(side="left")
        lbl(ph, "   English: возраст, лицо, волосы, одежда", FN.small, DIM).pack(side="left")
        self.c_desc = make_text(ri, 5)
        self.c_desc.pack(fill="both", expand=True)
        for w in (self.c_name, self.c_desc):
            w.bind("<FocusOut>", lambda e: self.save_character())
        self.char_on.trace_add("write", lambda *a: self.save_character())
        lbl(ri, "Диалог: в тексте сцены пишите строку «Имя: слова». Её произнесёт голос героя, "
                "остальное диктор. Герои в кадре выбираются на вкладке «Монтаж».", FN.small, DIM,
            wraplength=px(520), justify="left").pack(anchor="w", pady=(px(10), 0))
        self.call_btn = RBtn(ri, "Перерисовать все сцены с героями", self.redraw_all,
                             variant="secondary", height=40)
        self.call_btn.pack(side="bottom", fill="x", pady=(px(12), 0))
        self.show_character_image()

    def need_project(self):
        if not self.proj:
            messagebox.showinfo("Персонаж", "Сначала создайте или откройте проект.")
            return False
        return True

    def hero(self):
        if not self.proj:
            return None
        cast = migrate_cast(self.proj)
        return cast[self.hero_i] if 0 <= self.hero_i < len(cast) else None

    def refresh_hero_bar(self):
        for w in self.hero_bar.winfo_children():
            w.destroy()
        cast = migrate_cast(self.proj) if self.proj else []
        for i, h in enumerate(cast):
            RBtn(self.hero_bar, h["name"] or f"Герой {i + 1}", lambda k=i: self.select_hero(k),
                 variant="seg_on" if i == self.hero_i else "seg_off", height=30, pad=12,
                 font=FN.small_b).pack(side="left", padx=(0, px(5)))
        if len(cast) < 5:
            RBtn(self.hero_bar, "+ Герой", self.add_hero, variant="chip", height=30, pad=12,
                 font=FN.small_b).pack(side="left", padx=(0, px(5)))
        if cast:
            RBtn(self.hero_bar, "Удалить", self.delete_hero, variant="ghost", height=30, pad=8,
                 font=FN.small_b).pack(side="right")

    def voice_label(self, value):
        for k, v in voices_for(self.lang_var.get()).items():
            if v == value:
                return k
        return "Как у диктора"

    def load_character(self):
        cast = migrate_cast(self.proj)
        self.hero_i = min(self.hero_i, len(cast) - 1) if cast else 0
        self.fill_hero()

    def fill_hero(self):
        h = self.hero()
        self._loading = True
        try:
            self.c_voice.configure(values=["Как у диктора"] + list(voices_for(self.lang_var.get())))
            self.char_on.set(h["enabled"] if h else True)
            self.c_name.delete(0, "end")
            self.c_name.insert(0, h["name"] if h else "")
            self.c_desc.delete("1.0", "end")
            self.c_desc.insert("1.0", h["description"] if h else "")
            self.c_gender.set(next((k for k, v in self.GENDERS.items()
                                    if v == (h["gender"] if h else "")), "Не указан"))
            self.c_voice.set(self.voice_label(h["voice"]) if h else "Как у диктора")
        finally:
            self._loading = False
        self.refresh_hero_bar()
        self.show_character_image()

    def select_hero(self, i):
        self.save_character()
        self.hero_i = i
        self.fill_hero()

    def save_character(self):
        h = self.hero()
        if self._loading or not h:
            return
        h["enabled"] = bool(self.char_on.get())
        old = h["name"]
        h["name"] = self.c_name.get().strip() or h["name"]
        h["description"] = self.c_desc.get("1.0", "end").strip()
        h["gender"] = self.GENDERS.get(self.c_gender.get(), "")
        vl = self.c_voice.get()
        h["voice"] = voices_for(self.lang_var.get()).get(vl, "") if vl != "Как у диктора" else ""
        save_project(self.folder, self.proj)
        if old != h["name"]:
            self.refresh_hero_bar()
            self.rebuild_scene_cast()

    def add_hero(self):
        if not self.need_project():
            return
        self.save_character()
        cast = migrate_cast(self.proj)
        n = 1
        while any(c["id"] == f"h{n}" for c in cast):
            n += 1
        cast.append({"id": f"h{n}", "name": f"Герой {len(cast) + 1}", "description": "",
                     "gender": "", "image": "", "enabled": True, "voice": ""})
        self.hero_i = len(cast) - 1
        save_project(self.folder, self.proj)
        self.fill_hero()
        self.rebuild_scene_cast()

    def delete_hero(self):
        h = self.hero()
        if not h or not messagebox.askyesno("Удаление", f"Удалить героя «{h['name']}»?"):
            return
        if h["image"]:
            (self.folder / h["image"]).unlink(missing_ok=True)
        migrate_cast(self.proj).remove(h)
        for sc in self.proj["scenes"]:
            if "cast" in sc:
                sc["cast"] = [x for x in sc["cast"] if x != h["id"]]
        self.hero_i = max(self.hero_i - 1, 0)
        save_project(self.folder, self.proj)
        self.fill_hero()
        self.rebuild_scene_cast()

    def show_character_image(self):
        c = self.cprev
        c.delete("all")
        S = self.csz
        h = self.hero()
        p = self.folder / h["image"] if (h and h["image"] and self.folder) else None
        if p and p.exists():
            try:
                im = ImageOps.fit(Image.open(p).convert("RGB"), (S, S), Image.Resampling.LANCZOS)
                self._char_photo = ImageTk.PhotoImage(im)
                c.create_image(0, 0, anchor="nw", image=self._char_photo)
                return
            except Exception:
                pass
        self._char_photo = None
        msg = "Образа пока нет" if h else "Героев нет"
        c.create_text(S // 2, S // 2 - px(10), text=msg, fill=MUTED, font=FN.h3)
        c.create_text(S // 2, S // 2 + px(14), fill=DIM, font=FN.small, justify="center",
                      text="Нарисуйте героя по описанию\nили загрузите свой портрет" if h
                      else "Нажмите «+ Герой»")

    def draw_character(self):
        if not self.need_project() or not self.keys_ok():
            return
        self.save_character()
        h = self.hero()
        if not h or not h["description"]:
            messagebox.showinfo("Персонаж", "Сначала опишите внешность героя (English).")
            return
        key, folder, proj = self.okey.get().strip(), self.folder, self.proj
        self.log(f"Рисую образ героя {h['name']}...")

        def done(_):
            h["image"] = f"character_{h['id']}.png"
            save_project(folder, proj)
            self.show_character_image()
            self.log("ГОТОВО: образ героя обновлён. Перерисуйте сцены, чтобы он попал в видео.")
        self.bg(lambda: make_character(OpenAI(api_key=key), proj, folder / f"character_{h['id']}.png", h),
                done, self.cdraw_btn)

    def upload_character(self):
        h = self.hero()
        if not self.need_project() or not h:
            return
        p = filedialog.askopenfilename(filetypes=[("Изображения", "*.png *.jpg *.jpeg *.webp")])
        if not p:
            return
        im = Image.open(p).convert("RGB")
        im.thumbnail((1536, 1536))
        im.save(self.folder / f"character_{h['id']}.png")
        h["image"] = f"character_{h['id']}.png"
        save_project(self.folder, self.proj)
        self.show_character_image()
        self.log("Свой образ героя загружен")

    def remove_character(self):
        h = self.hero()
        if not self.need_project() or not h:
            return
        if h["image"] and (self.folder / h["image"]).exists():
            (self.folder / h["image"]).unlink()
        h["image"] = ""
        save_project(self.folder, self.proj)
        self.show_character_image()

    def redraw_all(self):
        if not self.need_project() or not self.keys_ok():
            return
        self.apply_fields()
        self.save_character()
        folder, proj, key = self.folder, self.proj, self.okey.get().strip()
        todo = [s for s in proj["scenes"] if scene_heroes(proj, s) and s["image_prompt"]]
        if not todo:
            messagebox.showinfo("Персонаж", "Нет сцен, в которых включены герои.")
            return
        cost = estimate_cost(len(todo) - 1)
        if not messagebox.askyesno("Перерисовать сцены",
                                   f"Будет нарисовано заново сцен: {len(todo)} (примерно {cost}). "
                                   "Старые картинки заменятся. Продолжить?"):
            return

        def work():
            oa = OpenAI(api_key=key)
            for i, s in enumerate(todo, 1):
                self.log(f"Герои в сценах: {i}/{len(todo)}")
                refs = char_refs(folder, proj, s)
                make_image(oa, build_prompt(proj, s, bool(refs)),
                           folder / "scenes" / f"{s['id']}.png", [r for _, r in refs], self.log)

        def done(_):
            self.refresh_list(self.cur)
            self.show_preview()
            self.log("ГОТОВО: сцены перерисованы с героями")
        self.bg(work, done, self.call_btn)

    # ---- вкладка «Монтаж»
    def build_editor(self, page):
        page.columnconfigure(0, minsize=px(320))
        page.columnconfigure(1, weight=1)
        page.columnconfigure(2, minsize=px(290))
        page.rowconfigure(0, weight=1)
        pad, gap = px(24), px(10)

        lc = card(page)
        lc.grid(row=0, column=0, sticky="nsew", padx=(pad, gap), pady=(pad, px(14)))
        hdr = tk.Frame(lc, bg=CARD)
        hdr.pack(fill="x", padx=px(14), pady=(px(14), px(8)))
        lbl(hdr, "Лента сцен", FN.h2).pack(side="left")
        self.count_lbl = lbl(hdr, "", FN.small, MUTED)
        self.count_lbl.pack(side="right")
        tb = tk.Frame(lc, bg=CARD)
        tb.pack(fill="x", padx=px(14), pady=(0, px(8)))
        for icon, tip, cmd, var in (("up", "Сдвинуть выше", self.move_up, "secondary"),
                                    ("down", "Сдвинуть ниже", self.move_down, "secondary"),
                                    ("copy", "Дублировать сцену", self.duplicate, "secondary"),
                                    ("trash", "Удалить сцену", self.delete, "danger")):
            b = RBtn(tb, "", cmd, variant=var, height=32, width=38, pad=0, icon=icon)
            b.pack(side="left", padx=(0, px(5)))
            Tip(b, tip)
        RBtn(tb, "+ Сцена", self.add, variant="primary", height=32, pad=14,
             font=FN.small_b).pack(side="right")
        self.slist = SceneList(lc, self.on_pick)
        self.slist.pack(fill="both", expand=True, padx=px(10), pady=(0, px(10)))

        cc = card(page)
        cc.grid(row=0, column=1, sticky="nsew", padx=gap, pady=(pad, px(14)))
        ci = tk.Frame(cc, bg=CARD)
        ci.pack(fill="both", expand=True, padx=px(18), pady=px(16))
        self.preview = tk.Canvas(ci, width=px(self.pw), height=px(self.ph), bg="#0A0A0B",
                                 highlightthickness=1, highlightbackground=BORDER)
        self.preview.pack()
        bottom = tk.Frame(ci, bg=CARD)
        bottom.pack(side="bottom", fill="x", pady=(px(10), 0))
        lbl(bottom, "Камера", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        self.eff_cb = ttk.Combobox(bottom, values=[EFFECT_LABELS[e] for e in EFFECTS],
                                   state="readonly", width=16, style="Dark.TCombobox",
                                   font=FN.base)
        self.eff_cb.pack(side="left")
        self.eff_cb.bind("<<ComboboxSelected>>", lambda e: self.effect_var.set(
            EFFECTS[self.eff_cb.current()]))
        self.effect_var.trace_add("write", lambda *a: self.sync_effect_cb())
        lbl(bottom, "Время", FN.small, MUTED).pack(side="left", padx=(px(16), px(8)))
        Stepper(bottom, self.dur_var, 0, 120, 0.5, fmt=lambda v: f"{v:g} с",
                zero_label="авто").pack(side="left")

        sr = tk.Frame(ci, bg=CARD)
        sr.pack(side="bottom", fill="x", pady=(px(8), 0))
        lbl(sr, "Звук сцены", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        self.sfx_var = tk.StringVar(value="Без звука")
        self.sfx_cb = ttk.Combobox(sr, values=list(SFX_LIB), textvariable=self.sfx_var,
                                   state="readonly", width=11, style="Dark.TCombobox",
                                   font=FN.base)
        self.sfx_cb.pack(side="left")
        self.sfx_cb.bind("<<ComboboxSelected>>", lambda e: self.auto_apply())
        lbl(sr, "Голос", FN.small, MUTED).pack(side="left", padx=(px(14), px(8)))
        self.mood_scene = tk.StringVar(value="Обычный")
        self.mood_cb = ttk.Combobox(sr, values=list(MOODS), textvariable=self.mood_scene,
                                    state="readonly", width=15, style="Dark.TCombobox",
                                    font=FN.base)
        self.mood_cb.pack(side="left")
        self.mood_cb.bind("<<ComboboxSelected>>", lambda e: self.auto_apply())
        Tip(self.mood_cb, "Тип голоса в этой сцене: грубый, мрачный, злой, испуганный, шёпот... "
                          "Нажмите «Озвучить и послушать»")

        vr = tk.Frame(ci, bg=CARD)
        vr.pack(side="bottom", fill="x", pady=(px(8), 0))
        lbl(vr, "Темп", FN.small, MUTED).pack(side="left", padx=(0, px(4)))
        self.tempo_var = tk.IntVar(value=0)
        Slider(vr, self.tempo_var, -40, 40, width=130).pack(side="left")
        self.tempo_lbl = lbl(vr, "0%", FN.small_b, GOLD_TXT, width=5)
        self.tempo_lbl.pack(side="left")
        lbl(vr, "Тон", FN.small, MUTED).pack(side="left", padx=(px(6), px(4)))
        self.pitch_var = tk.IntVar(value=0)
        Slider(vr, self.pitch_var, -30, 30, width=130).pack(side="left")
        self.pitch_lbl = lbl(vr, "0", FN.small_b, GOLD_TXT, width=4)
        self.pitch_lbl.pack(side="left")
        for var, lab, suf in ((self.tempo_var, self.tempo_lbl, "%"), (self.pitch_var, self.pitch_lbl, "")):
            var.trace_add("write", lambda *a, v=var, l=lab, f=suf: (
                l.configure(text=f"{v.get():+d}{f}" if v.get() else f"0{f}"), self.auto_apply()))
        vc = tk.Frame(ci, bg=CARD)
        vc.pack(side="bottom", fill="x", pady=(px(8), 0))
        lbl(vc, "Голос сцены", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        self.voice_scene = tk.StringVar(value="Как у диктора")
        self.voice_scene_cb = ttk.Combobox(vc, values=["Как у диктора"], textvariable=self.voice_scene,
                                           state="readonly", width=28, style="Dark.TCombobox",
                                           font=FN.base)
        self.voice_scene_cb.pack(side="left")
        self.voice_scene_cb.bind("<<ComboboxSelected>>", lambda e: self.auto_apply())

        self.ai_var = tk.BooleanVar(value=False)
        ar = tk.Frame(ci, bg=CARD)
        ar.pack(side="bottom", fill="x", pady=(px(8), 0))
        self.ai_btn = RBtn(ar, "Оживить", self.animate_scene, variant="primary", height=30,
                           pad=12, font=FN.small_b)
        self.ai_btn.pack(side="right")
        Tip(self.ai_btn, "ИИ оживит картинку (платно, нужен ключ fal.ai)")
        self.d2_btn = RBtn(ar, "2D", self.anim2d_scene, variant="secondary", height=30,
                           pad=12, font=FN.small_b)
        self.d2_btn.pack(side="right", padx=(0, px(8)))
        Tip(self.d2_btn, "2D-мультфильм бесплатно: свои персонажи с эмоциями и жестами, инфографика, "
                         "графики, карты. Ключ fal.ai не нужен")
        self.motion_btn = RBtn(ar, "Промпт ✨", self.auto_motion, variant="secondary", height=30,
                               pad=10, font=FN.small_b)
        self.motion_btn.pack(side="right", padx=(0, px(8)))
        Tip(self.motion_btn, "Напишите коротко, что делает герой (хоть по-русски: «Дэйл бежит»), "
                             "Claude составит точный промпт движения. Пусто: придумает сам")
        self.motion = make_entry(ar)
        self.motion.pack(side="right", fill="x", expand=True, padx=(0, px(8)), ipady=px(4))
        Tip(self.motion, "Что должно двигаться (English). Пусто: ИИ решит сам")
        self.motion.bind("<FocusOut>", lambda e: self.auto_apply())
        lbl(ar, "Движение", FN.small, MUTED).pack(side="left", padx=(0, px(8)))

        cr = tk.Frame(ci, bg=CARD)
        cr.pack(side="bottom", fill="x", pady=(px(8), 0))
        lbl(cr, "В кадре", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        self.cast_row = tk.Frame(cr, bg=CARD)
        self.cast_row.pack(side="left")
        t2 = Toggle(cr, self.ai_var)
        t2.pack(side="right")
        self.key_btn = RBtn(cr, "★ ключевая", self.toggle_key, variant="seg_off", height=26,
                            pad=10, font=FN.small_b)
        self.key_btn.pack(side="right", padx=(0, px(14)))
        Tip(self.key_btn, "Ключевые сцены оживляются отдельной кнопкой: так дешевле")
        self.info_btn = RBtn(cr, "инфо", self.show_info_dialog, variant="seg_off", height=26,
                             pad=10, font=FN.small_b)
        self.info_btn.pack(side="right", padx=(0, px(8)))
        Tip(self.info_btn, "Инфографика: всплывающие подписи с указкой, таймер, счётчик, "
                           "выделение слов в субтитрах")
        self.hit_btn = RBtn(cr, "удар", self.toggle_hit, variant="seg_off", height=26,
                            pad=10, font=FN.small_b)
        self.hit_btn.pack(side="right", padx=(0, px(8)))
        Tip(self.hit_btn, "Тишина перед репликой и глубокий удар: для поворота сюжета")
        self.talk_btn = RBtn(cr, "говорит", self.toggle_talk, variant="seg_off", height=26,
                             pad=10, font=FN.small_b)
        self.talk_btn.pack(side="right", padx=(0, px(8)))
        Tip(self.talk_btn, "Говорящий кадр: губы героя двигаются под озвучку (платно, fal.ai)")
        Tip(t2, "Использовать живой клип ИИ вместо движения камеры")
        lbl(cr, "Живой кадр", FN.small, MUTED).pack(side="right", padx=(0, px(6)))
        self.ai_var.trace_add("write", lambda *a: self.auto_apply())

        nh = tk.Frame(ci, bg=CARD)
        nh.pack(fill="x", pady=(px(12), px(5)))
        lbl(nh, "Текст диктора", FN.bold).pack(side="left")
        hint = lbl(nh, "  (Имя: слова)", FN.small, DIM)
        hint.pack(side="left")
        Tip(hint, "«Имя: слова» = реплика героя другим голосом")
        RBtn(nh, "Слушать", self.play_voice, height=28, pad=10, variant="ghost",
             font=FN.small_b).pack(side="right")
        self.listen_scene_btn = RBtn(nh, "Озвучить и послушать", self.apply_listen,
                                     variant="primary", height=28, pad=10, font=FN.small_b)
        self.listen_scene_btn.pack(side="right", padx=(0, px(6)))
        Tip(self.listen_scene_btn, "Озвучит эту сцену выбранным голосом, темпом и типом и сразу "
                                   "проиграет. Голоса Microsoft бесплатны")
        self.t_narr = make_text(ci, 2)
        self.t_narr.pack(fill="x")
        ph = tk.Frame(ci, bg=CARD)
        ph.pack(fill="x", pady=(px(10), px(5)))
        lbl(ph, "Промпт картинки", FN.bold).pack(side="left")
        lbl(ph, "   English", FN.small, DIM).pack(side="left")
        RBtn(ph, "Заменить…", self.replace_image, height=28, pad=12,
             font=FN.small_b).pack(side="right")
        RBtn(ph, "Нарисовать заново", self.regen_image, height=28, pad=12,
             font=FN.small_b).pack(side="right", padx=(0, px(6)))
        self.t_prompt = make_text(ci, 2)
        self.t_prompt.pack(fill="both", expand=True)
        for t in (self.t_narr, self.t_prompt):
            t.bind("<FocusOut>", lambda e: self.apply_fields())
        self.effect_var.trace_add("write", lambda *a: self.auto_apply())
        self.dur_var.trace_add("write", lambda *a: self.auto_apply())

        rc = card(page)
        rc.grid(row=0, column=2, sticky="nsew", padx=(gap, pad), pady=(pad, px(14)))
        ri = tk.Frame(rc, bg=CARD)
        ri.pack(fill="both", expand=True, padx=px(18), pady=px(16))
        lbl(ri, "Вся лента", FN.h2).pack(anchor="w")
        self.title_lbl = lbl(ri, "", FN.small, MUTED, wraplength=px(240), justify="left")
        self.title_lbl.pack(anchor="w", pady=(px(2), px(8)))
        tk.Frame(ri, bg=BORDER, height=1).pack(fill="x", pady=(0, px(10)))
        lbl(ri, "2D-мультфильм (бесплатно, свои персонажи)", FN.small, MUTED).pack(anchor="w")
        self.d2_all_btn = RBtn(ri, "2D-мультфильм для всех сцен", self.anim2d_all, variant="primary",
                               height=36, font=FN.small_b)
        self.d2_all_btn.pack(fill="x", pady=(px(4), 0))
        self.d2_aibg = tk.BooleanVar(value=False)
        tg_ = tk.Frame(ri, bg=CARD)
        tg_.pack(fill="x", pady=(px(6), 0))
        Toggle(tg_, self.d2_aibg).pack(side="left")
        lbl(tg_, "ИИ дорисовывает фоны под действие (OpenAI, платно)", FN.small, MUTED).pack(side="left", padx=px(8))
        self.d2_cs_cb = ttk.Combobox(ri, values=list(INFO_CS_LABELS), state="readonly", width=26, style="Dark.TCombobox", font=FN.small)
        self.d2_cs_cb.set("Как в рисовке по умолчанию")
        self.d2_cs_cb.pack(anchor="w", pady=(px(6), 0))
        self.d2_cs_cb.bind("<<ComboboxSelected>>", lambda e: self.d2_on_cs())
        RBtn(ri, "Анимация по ролику (файл или ссылка)…", lambda: self.learn_anim("editor"), variant="secondary",
             height=34, font=FN.small).pack(fill="x", pady=(px(6), 0))
        lbl(ri, "Герои с эмоциями, жестами и ртом под озвучку, плашки, счётчики, графики, иконки, карты, "
                "окно комментария. Картинки OpenAI не нужны.", FN.tiny, DIM,
            wraplength=px(240), justify="left").pack(anchor="w", pady=(px(3), px(8)))
        tk.Frame(ri, bg=BORDER, height=1).pack(fill="x", pady=(0, px(10)))
        lbl(ri, "Оживление (ИИ, платно, ключ fal.ai)", FN.small, MUTED).pack(anchor="w")
        qcb = ttk.Combobox(ri, values=list(AI_QUALITY_LABELS), textvariable=self.ai_q,
                           state="readonly", width=26, style="Dark.TCombobox", font=FN.small)
        qcb.pack(anchor="w", pady=(px(4), px(6)))
        self.ai_all_btn = RBtn(ri, "Оживить ключевые сцены", lambda: self.animate_all(True),
                               variant="primary", height=36, font=FN.small_b)
        self.ai_all_btn.pack(fill="x")
        RBtn(ri, "Оживить все сцены", lambda: self.animate_all(False), variant="secondary",
             height=32, font=FN.small_b).pack(fill="x", pady=(px(6), 0))
        lbl(ri, "Ключевые сцены отметил Claude (★ в Монтаже), их можно менять. Остальные "
                "остаются с движением камеры, это бесплатно.", FN.tiny, DIM,
            wraplength=px(240), justify="left").pack(anchor="w", pady=(px(3), 0))
        RBtn(ri, "Разбить сцену по фразам", self.split_current, variant="secondary", height=34,
             font=FN.small_b).pack(fill="x", pady=(px(12), 0))
        RBtn(ri, "Разбить все длинные сцены", self.split_all, variant="secondary", height=34,
             font=FN.small_b).pack(fill="x", pady=(px(6), 0))
        lbl(ri, "Кадр меняется на каждой фразе озвучки. Новые картинки платные, около $0.015 "
                "каждая.", FN.tiny, DIM, wraplength=px(240), justify="left").pack(
            anchor="w", pady=(px(3), 0))
        RBtn(ri, "Улучшить сценарий: редактор и хуки", self.show_improve, variant="secondary",
             height=34, font=FN.small_b).pack(fill="x", pady=(px(12), 0))
        self.talk_btn_all = RBtn(ri, "Сделать говорящие кадры", None, variant="secondary",
                                 height=34, font=FN.small_b)
        self.talk_btn_all.configure(command=lambda: self.talk_all(self.talk_btn_all))
        self.talk_btn_all.pack(fill="x", pady=(px(6), 0))
        RBtn(ri, "Разнообразить камеру", self.vary_camera, variant="secondary", height=34,
             font=FN.small_b).pack(fill="x", pady=(px(6), 0))
        RBtn(ri, "ИИ-режиссёр: звуки и инфографика", self.show_director, variant="secondary",
             height=34, font=FN.small_b).pack(fill="x", pady=(px(6), 0))
        RBtn(ri, "К выпуску: сборка и обложка  →", lambda: self.show_page("publish"),
             variant="primary", height=48, font=FN.bold).pack(side="bottom", fill="x")

        self.empty = tk.Frame(page, bg=BG)
        self.empty.place(relx=0, rely=0, relwidth=1, relheight=1)
        box = card(self.empty)
        box.place(relx=0.5, rely=0.45, anchor="center")
        bi = tk.Frame(box, bg=CARD)
        bi.pack(padx=px(60), pady=px(30))
        emb = brand_image("emblem.png", px(150))
        if emb:
            tk.Label(bi, image=emb, bg=CARD, bd=0).pack(pady=(0, px(10)))
        lbl(bi, "Проект ещё не создан", FN.h1).pack()
        lbl(bi, "Создайте сцены из идеи или откройте проект, сделанный раньше.",
            FN.base, MUTED).pack(pady=(px(6), px(22)))
        br = tk.Frame(bi, bg=CARD)
        br.pack()
        RBtn(br, "Перейти к созданию", lambda: self.show_page("create"), variant="primary",
             height=44, pad=26).pack(side="left")
        RBtn(br, "Открыть проект…", self.on_open, variant="secondary", height=44,
             pad=22).pack(side="left", padx=px(10))

    # ---- вкладка «Выпуск»
    def combo(self, parent, values, var, width):
        cb = ttk.Combobox(parent, values=values, textvariable=var, state="readonly",
                          width=width, style="Dark.TCombobox", font=FN.base)
        return cb

    def build_publish(self, page):
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        sf = ScrollFrame(page)
        sf.grid(row=0, column=0, sticky="nsew", padx=px(24), pady=(px(24), px(14)))
        body = sf.inner
        gap = px(10)
        for c in range(3):
            body.columnconfigure(c, weight=1, uniform="p")

        # колонка 1: видео
        c0 = card(body)
        c0.grid(row=0, column=0, sticky="nsew", padx=(0, gap), pady=(0, px(6)))
        i0 = tk.Frame(c0, bg=CARD)
        i0.pack(fill="both", expand=True, padx=px(20), pady=px(18))
        lbl(i0, "Видео", FN.h2).pack(anchor="w")
        lbl(i0, "Формат", FN.small, MUTED).pack(anchor="w", pady=(px(10), px(5)))
        Segmented(i0, ["16:9", "9:16"], self.fmt_var,
                  {"16:9": "16:9  YouTube", "9:16": "9:16  Shorts"}).pack(anchor="w")
        tk.Frame(i0, bg=BORDER, height=1).pack(fill="x", pady=(px(14), px(4)))
        self.toggle_row(i0, "Субтитры на видео", "Слова появляются на экране", self.subs)
        lbl(i0, "Стиль субтитров", FN.small, MUTED).pack(anchor="w", pady=(px(4), px(4)))
        self.combo(i0, list(SUB_STYLES), self.sub_style_var, 24).pack(anchor="w")
        row = tk.Frame(i0, bg=CARD)
        row.pack(fill="x", pady=(px(8), 0))
        ca = tk.Frame(row, bg=CARD)
        ca.pack(side="left")
        lbl(ca, "Цвет слова", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        self.combo(ca, list(SUB_COLORS), self.sub_color_var, 10).pack(anchor="w")
        cb = tk.Frame(row, bg=CARD)
        cb.pack(side="left", padx=(px(12), 0))
        lbl(cb, "Шрифт", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        self.combo(cb, SUB_FONTS, self.sub_font_var, 11).pack(anchor="w")
        tk.Frame(i0, bg=BORDER, height=1).pack(fill="x", pady=(px(14), px(4)))
        self.toggle_row(i0, "Плавные переходы", "Мягкое появление и затухание", self.fade)
        tk.Frame(i0, bg=BORDER, height=1).pack(fill="x", pady=(px(8), px(10)))
        lbl(i0, "Цвет и плёнка", FN.bold).pack(anchor="w")
        self.combo(i0, list(LOOKS), self.look_var, 24).pack(anchor="w", pady=(px(6), 0))
        self.toggle_row(i0, "Плёночное зерно", "Лёгкий шум, как на киноплёнке", self.grain)
        self.toggle_row(i0, "Виньетка", "Затемнение по краям кадра", self.vignette)
        self.toggle_row(i0, "Приглушать музыку под голос",
                        "Музыка тише, когда говорит диктор", self.duck)
        lbl(i0, "Переход между кадрами", FN.bold).pack(anchor="w", pady=(px(6), 0))
        self.combo(i0, list(TRANSITIONS), self.trans_var, 24).pack(anchor="w", pady=(px(6), 0))
        self.toggle_row(i0, "Встряски каждые 9 секунд",
                        "Резкий наезд и вспышка: зритель не засыпает", self.punch)
        tk.Frame(i0, bg=BORDER, height=1).pack(fill="x", pady=(px(8), px(4)))
        self.toggle_row(i0, "Звуковые эффекты", "Дождь, шаги, ветер: выбираются в каждой сцене",
                        self.sfx_on)
        er = tk.Frame(i0, bg=CARD)
        er.pack(fill="x", pady=(px(2), 0))
        lbl(er, "Громкость эффектов", FN.small, MUTED).pack(side="left")
        self.sfx_lbl = lbl(er, "", FN.small_b, TEXT, width=5, anchor="e")
        self.sfx_lbl.pack(side="right")
        Slider(er, self.sfx_vol, 0, 100, width=130).pack(side="right", padx=px(6))
        self.sfx_vol.trace_add("write", lambda *a: self.sfx_lbl.configure(
            text=f"{self.sfx_vol.get()}%"))
        self.sfx_lbl.configure(text=f"{self.sfx_vol.get()}%")
        tk.Frame(i0, bg=BORDER, height=1).pack(fill="x", pady=(px(10), px(10)))
        lbl(i0, "Фоновая музыка", FN.bold).pack(anchor="w")
        self.music_var = tk.StringVar(value="Без музыки")
        self.music_cb = self.combo(i0, list(MUSIC_LIB) + ["Свой файл…"], self.music_var, 24)
        self.music_cb.pack(anchor="w", pady=(px(6), 0))
        self.music_cb.bind("<<ComboboxSelected>>", lambda e: self.on_music_pick())
        self.music_lbl = lbl(i0, "", FN.small, MUTED, wraplength=px(300), justify="left")
        self.music_lbl.pack(anchor="w", pady=(px(4), px(6)))
        mr = tk.Frame(i0, bg=CARD)
        mr.pack(fill="x", pady=(0, px(4)))
        self.combo(mr, list(AI_MOODS), self.mood_var, 12).pack(side="left")
        self.mus_btn = RBtn(mr, "Создать музыку ИИ", self.gen_music, variant="secondary",
                            height=30, pad=12, font=FN.small_b)
        self.mus_btn.pack(side="left", padx=(px(8), 0))
        Tip(self.mus_btn, "Свой трек под настроение истории (платно, ключ fal.ai, около $0.20)")
        vr = tk.Frame(i0, bg=CARD)
        vr.pack(fill="x", pady=(px(4), 0))
        lbl(vr, "Громкость", FN.small, MUTED).pack(side="left")
        self.vol_lbl = lbl(vr, "", FN.small_b, TEXT, width=5, anchor="e")
        self.vol_lbl.pack(side="right")
        Slider(vr, self.vol, 0, 60, width=130).pack(side="right", padx=px(6))
        self.music.trace_add("write", lambda *a: self.refresh_music())
        self.vol.trace_add("write", lambda *a: self.vol_lbl.configure(text=f"{self.vol.get()}%"))
        self.refresh_music()
        self.vol_lbl.configure(text=f"{self.vol.get()}%")
        tk.Frame(i0, bg=BORDER, height=1).pack(fill="x", pady=(px(14), px(12)))
        self.render_btn = RBtn(i0, "Собрать видео", self.on_render, variant="primary",
                               height=48, font=FN.h3)
        self.render_btn.pack(fill="x")
        RBtn(i0, "Открыть папку", self.open_folder, variant="secondary", height=38).pack(
            fill="x", pady=(px(10), 0))
        lbl(i0, "Пересобираются только изменённые сцены, повторная сборка быстрая.",
            FN.tiny, DIM, wraplength=px(300), justify="left").pack(anchor="w", pady=(px(10), 0))

        # колонка 2: обложка
        c1 = card(body)
        c1.grid(row=0, column=1, sticky="nsew", padx=gap, pady=(0, px(6)))
        i1 = tk.Frame(c1, bg=CARD)
        i1.pack(fill="both", expand=True, padx=px(20), pady=px(18))
        lbl(i1, "Обложка YouTube", FN.h2).pack(anchor="w")
        lbl(i1, "3 варианта: яркая картинка, крупный текст, лицо героя.", FN.small, MUTED,
            wraplength=px(300), justify="left").pack(anchor="w", pady=(px(2), px(10)))
        lbl(i1, "Текст на обложке (2-4 слова)", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        self.th_text = make_entry(i1)
        self.th_text.pack(fill="x", ipady=px(7))
        tb = tk.Frame(i1, bg=CARD)
        tb.pack(fill="x", pady=(px(10), px(10)))
        self.th_btn = RBtn(tb, "Сделать 3 обложки", self.make_thumbs, variant="primary",
                           height=36, pad=14, font=FN.small_b)
        self.th_btn.pack(side="left")
        RBtn(tb, "Обновить текст", self.retext_thumbs, variant="secondary", height=36, pad=12,
             font=FN.small_b).pack(side="left", padx=(px(6), 0))
        self.th_cost = lbl(i1, "", FN.tiny, DIM)
        self.th_cost.pack(anchor="w", pady=(0, px(8)))
        self.th_cv, self.th_photos = {}, {}
        names = {1: "1. Яркая картинка", 2: "2. Крупный текст", 3: "3. Лицо героя"}
        for i in (1, 2, 3):
            lbl(i1, names[i], FN.small_b, GOLD_TXT).pack(anchor="w", pady=(px(4), px(3)))
            cv = tk.Canvas(i1, width=px(300), height=px(169), bg="#0A0A0B",
                           highlightthickness=1, highlightbackground=BORDER)
            cv.pack(anchor="w")
            self.th_cv[i] = cv
            rb = tk.Frame(i1, bg=CARD)
            rb.pack(anchor="w", pady=(px(4), 0))
            RBtn(rb, "Открыть", lambda k=i: self.open_thumb(k), height=26, pad=10,
                 font=FN.small_b).pack(side="left")
            RBtn(rb, "Сохранить как…", lambda k=i: self.save_thumb(k), height=26, pad=10,
                 font=FN.small_b).pack(side="left", padx=(px(6), 0))

        # колонка 3: публикация
        c2 = card(body)
        c2.grid(row=0, column=2, sticky="nsew", padx=(gap, 0), pady=(0, px(6)))
        i2 = tk.Frame(c2, bg=CARD)
        i2.pack(fill="both", expand=True, padx=px(20), pady=px(18))
        lbl(i2, "Публикация на YouTube", FN.h2).pack(anchor="w")
        lbl(i2, "Всё готово для загрузки: копируйте в один клик.", FN.small, MUTED).pack(
            anchor="w", pady=(px(2), px(8)))

        def head(text, cmd):
            r = tk.Frame(i2, bg=CARD)
            r.pack(fill="x", pady=(px(8), px(4)))
            lbl(r, text, FN.bold).pack(side="left")
            RBtn(r, "Копировать", cmd, height=26, pad=10, font=FN.small_b).pack(side="right")
        head("Название", lambda: self.copy_text(self.y_title.get(), "Название"))
        self.y_title = make_entry(i2)
        self.y_title.pack(fill="x", ipady=px(7))
        r = tk.Frame(i2, bg=CARD)
        r.pack(fill="x", pady=(px(10), px(4)))
        lbl(r, "Описание с главами", FN.bold).pack(side="left")
        RBtn(r, "Копировать", lambda: self.copy_text(self.y_desc.get("1.0", "end").strip(),
                                                      "Описание"),
             height=26, pad=10, font=FN.small_b).pack(side="right")
        RBtn(r, "Пересчитать главы", self.recalc_chapters, variant="ghost", height=26, pad=8,
             font=FN.small_b).pack(side="right", padx=(0, px(4)))
        self.y_desc = make_text(i2, 9)
        self.y_desc.pack(fill="x")
        head("Теги", lambda: self.copy_text(self.y_tags.get("1.0", "end").strip(), "Теги"))
        self.y_tags = make_text(i2, 3)
        self.y_tags.pack(fill="x")
        for w in (self.y_title, self.y_desc, self.y_tags, self.th_text):
            w.bind("<FocusOut>", lambda e: self.save_publish())
        RBtn(i2, "Копировать всё сразу", self.copy_all, variant="secondary", height=38).pack(
            fill="x", pady=(px(12), 0))
        RBtn(i2, "Папка с файлами (видео, субтитры .srt)", self.open_folder, variant="ghost",
             height=32, font=FN.small_b).pack(fill="x", pady=(px(4), 0))
        tk.Frame(i2, bg=BORDER, height=1).pack(fill="x", pady=(px(14), px(10)))
        lbl(i2, "Расходы на API", FN.h3).pack(anchor="w")
        self.cost_lbl = lbl(i2, "", FN.small, MUTED, justify="left", wraplength=px(300))
        self.cost_lbl.pack(anchor="w", pady=(px(4), 0))
        lbl(i2, "Цифры примерные: считаются по прайсу в момент запроса.", FN.tiny, DIM,
            wraplength=px(300), justify="left").pack(anchor="w", pady=(px(6), 0))

    def on_music_pick(self):
        v = self.music_var.get()
        if v == "Свой файл…":
            self.pick_music()
        elif v == "Без музыки":
            self.music.set("")
        else:
            self.music.set(str(HERE / "music" / MUSIC_LIB[v]))

    def gen_music(self):
        if not self.need_project() or not self.fal_ok():
            return
        if not messagebox.askyesno("Музыка ИИ", f"Создать трек под историю (около "
                                   f"${AI_MUSIC_PRICE:.2f})? Займёт около минуты."):
            return
        key, folder, proj = self.fkey.get().strip(), self.folder, self.proj
        mood = self.mood_var.get()
        total = sum(float(s.get("duration") or 6) for s in proj["scenes"])
        out = folder / "music_ai.mp3"
        self.log("Создаю музыку под историю...")

        def done(_):
            self.music.set(str(out))
            self.log("ГОТОВО: музыка создана и выбрана для видео")
        self.bg(lambda: make_ai_music(key, mood, proj.get("title", ""), total + 5, out, self.log),
                done, self.mus_btn)

    def sync_music_cb(self):
        p = self.music.get()
        label = "Без музыки"
        if p:
            label = "Свой файл…"
            for k, f in MUSIC_LIB.items():
                if f and Path(p).name == f and Path(p).parent.name == "music":
                    label = k
        self.music_var.set(label)

    def copy_text(self, text, what):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()
        self.log(f"Скопировано: {what}")

    def copy_all(self):
        if not self.need_project():
            return
        self.save_publish()
        tags = self.y_tags.get("1.0", "end").strip()
        self.copy_text(f"{self.y_title.get().strip()}\n\n"
                       f"{self.y_desc.get('1.0', 'end').strip()}\n\n{tags}", "название, описание и теги")

    def ensure_durations(self):
        for sc in self.proj["scenes"]:
            if sc.get("dur_calc"):
                continue
            m = float(sc.get("duration") or 0)
            ap = self.folder / "scenes" / f"{sc['id']}.mp3"
            try:
                sc["dur_calc"] = round(m if m > 0 else (audio_duration(ap) + 0.4
                                                         if ap.exists() else 3.0), 2)
            except Exception:
                pass

    def recalc_chapters(self):
        if not self.need_project():
            return
        self.ensure_durations()
        self.proj.pop("yt_description", None)
        self.y_desc.delete("1.0", "end")
        self.y_desc.insert("1.0", youtube_description(self.proj))
        self.save_publish()
        self.log("Главы пересчитаны по длине сцен")

    def load_publish(self):
        pj = self.proj
        self._loading = True
        try:
            self.y_title.delete(0, "end")
            self.y_title.insert(0, pj.get("title") or "")
            self.y_desc.delete("1.0", "end")
            self.ensure_durations()
            self.y_desc.insert("1.0", pj.get("yt_description") or youtube_description(pj))
            self.y_tags.delete("1.0", "end")
            self.y_tags.insert("1.0", ", ".join(pj.get("tags") or []))
            self.th_text.delete(0, "end")
            self.th_text.insert(0, pj.get("thumb_text") or " ".join((pj.get("title") or "").split()[:3]).upper())
        finally:
            self._loading = False
        self.show_thumbs()
        self.refresh_costs()

    def save_publish(self):
        if self._loading or not self.proj:
            return
        pj = self.proj
        pj["title"] = self.y_title.get().strip()
        pj["yt_description"] = self.y_desc.get("1.0", "end").strip()
        pj["tags"] = [t.strip() for t in self.y_tags.get("1.0", "end").replace("\n", ",").split(",")
                      if t.strip()]
        pj["thumb_text"] = self.th_text.get().strip()
        norm = ", ".join(pj["tags"])
        if self.y_tags.get("1.0", "end").strip() != norm:
            self.y_tags.delete("1.0", "end")
            self.y_tags.insert("1.0", norm)
        save_project(self.folder, pj)
        self.title_lbl.configure(text=pj["title"] or "Без названия")

    def show_thumbs(self):
        for i, cv in self.th_cv.items():
            cv.delete("all")
            p = self.folder / f"thumb_{i}.jpg" if self.folder else None
            if p and p.exists():
                try:
                    im = ImageOps.fit(Image.open(p).convert("RGB"), (px(300), px(169)),
                                      Image.Resampling.LANCZOS)
                    self.th_photos[i] = ImageTk.PhotoImage(im)
                    cv.create_image(0, 0, anchor="nw", image=self.th_photos[i])
                    continue
                except Exception:
                    pass
            cv.create_text(px(150), px(84), text="Обложки пока нет", fill=DIM, font=FN.small)
        self.th_cost.configure(text=f"Две картинки ИИ, примерно ${2 * IMAGE_PRICES.get((IMAGE_MODEL, IMAGE_QUALITY), 0.02):.2f}. Вторая берётся из сцены 1.")

    def make_thumbs(self):
        if not self.need_project() or not self.keys_ok():
            return
        if not self.proj["scenes"]:
            messagebox.showinfo("Обложка", "В проекте нет сцен.")
            return
        self.save_publish()
        folder, proj, key = self.folder, self.proj, self.okey.get().strip()
        text = self.th_text.get().strip() or (proj.get("title") or "")[:30]
        self.log("Рисую 3 обложки...")

        def done(_):
            self.show_thumbs()
            self.refresh_costs()
            self.log("ГОТОВО: 3 обложки сохранены в папке проекта (thumb_1.jpg ...)")
        self.bg(lambda: make_thumbnails(OpenAI(api_key=key), proj, folder, text, self.log),
                done, self.th_btn)

    def retext_thumbs(self):
        if not self.need_project():
            return
        self.save_publish()
        text = self.th_text.get().strip()
        n = 0
        for i in (1, 2, 3):
            if (self.folder / f"thumb_base_{i}.png").exists():
                compose_thumb(self.folder, i, text)
                n += 1
        self.show_thumbs()
        self.log("Текст на обложках обновлён" if n else "Сначала нажмите «Сделать 3 обложки»")

    def open_thumb(self, i):
        p = self.folder / f"thumb_{i}.jpg" if self.folder else None
        if p and p.exists():
            open_path(p)
        else:
            messagebox.showinfo("Обложка", "Этой обложки ещё нет.")

    def save_thumb(self, i):
        p = self.folder / f"thumb_{i}.jpg" if self.folder else None
        if not (p and p.exists()):
            messagebox.showinfo("Обложка", "Этой обложки ещё нет.")
            return
        dst = filedialog.asksaveasfilename(defaultextension=".jpg", initialfile=f"thumbnail_{i}.jpg",
                                           filetypes=[("JPEG", "*.jpg")])
        if dst:
            shutil.copy(p, dst)

    def refresh_costs(self):
        month = spent(month=True)
        self.spent_lbl.configure(text=f"${month:.2f}")
        if not self.folder:
            self.cost_lbl.configure(text=f"В этом месяце: ${month:.2f}")
            return
        try:
            rows = json.loads((OUT_ROOT / "usage.json").read_text(encoding="utf-8"))
        except Exception:
            rows = []
        by = {}
        for r in rows:
            if r.get("project") == self.folder.name:
                by[r["what"]] = by.get(r["what"], 0) + r["usd"]
        lines = [f"{k}: ${v:.2f}" for k, v in sorted(by.items(), key=lambda x: -x[1])]
        tot = sum(by.values())
        self.cost_lbl.configure(
            text=f"Это видео: ${tot:.2f}\n" + ("\n".join(lines) + "\n" if lines else "")
            + f"В этом месяце всего: ${month:.2f}")

    # ---- лицензия
    def refresh_license(self):
        lic, text, left = lic_status()
        self.lic_btn.configure(text=text)
        self.spent_lbl.configure(text=f"${spent(month=True):.2f}")

    def license_gate(self):
        lic, text, left = lic_status()
        if lic or left > 0:
            return True
        messagebox.showinfo("Пробная версия закончилась",
                            "Пробные видео закончились. Введите ключ активации, чтобы продолжить.")
        self.show_license()
        return False

    def show_license(self):
        dlg = tk.Toplevel(self)
        dlg.title("Активация")
        dlg.configure(bg=CARD)
        dlg.transient(self)
        dlg.resizable(False, False)
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(28), pady=px(24))
        lic, text, left = lic_status()
        lbl(box, "Активация программы", FN.h2).pack(anchor="w")
        lbl(box, text, FN.small, GOOD if lic else WARN).pack(anchor="w", pady=(px(2), px(12)))
        lbl(box, "Код этого компьютера (отправьте его продавцу)", FN.small, MUTED).pack(anchor="w")
        r = tk.Frame(box, bg=CARD)
        r.pack(fill="x", pady=(px(4), px(12)))
        code = make_entry(r)
        code.insert(0, machine_code())
        code.configure(state="readonly")
        code.pack(side="left", fill="x", expand=True, ipady=px(7))
        RBtn(r, "Копировать", lambda: self.copy_text(machine_code(), "код компьютера"),
             height=34, pad=12, font=FN.small_b).pack(side="left", padx=(px(6), 0))
        lbl(box, "Ключ активации", FN.small, MUTED).pack(anchor="w")
        key = make_text(box, 4)
        key.configure(width=60)
        key.pack(fill="x", pady=(px(4), px(8)))
        msg = lbl(box, "", FN.small, MUTED, wraplength=px(480), justify="left")
        msg.pack(anchor="w")

        def go():
            ok, info = activate_license(key.get("1.0", "end"))
            if ok:
                self.refresh_license()
                messagebox.showinfo("Активация", "Готово! Программа активирована.")
                dlg.destroy()
            else:
                msg.configure(text=str(info), fg=BAD)
        RBtn(box, "Активировать", go, variant="primary", height=40, pad=24).pack(
            anchor="w", pady=(px(8), 0))
        lbl(box, CONTACT_TEXT, FN.tiny, DIM, wraplength=px(480), justify="left").pack(
            anchor="w", pady=(px(10), 0))
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx() + px(200)}+{self.winfo_rooty() + px(120)}")

    # ---- пакетный режим
    def show_batch(self, prefill=None):
        dlg = tk.Toplevel(self)
        dlg.title("Пакет из идей")
        dlg.configure(bg=CARD)
        dlg.transient(self)
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(28), pady=px(24))
        lbl(box, "Пакет видео", FN.h2).pack(anchor="w")
        lbl(box, "Каждая строка: одна идея (лучше по-английски). Для каждой программа создаст "
                 "проект по очереди. Стиль, язык, голос и число сцен берутся с вкладки «Создание».",
            FN.small, MUTED, wraplength=px(560), justify="left").pack(anchor="w", pady=(px(2), px(10)))
        txt = make_text(box, 8)
        txt.configure(width=70)
        txt.pack(fill="x")
        txt.insert("1.0", "\n".join(" ".join(x.split()) for x in prefill) if prefill
                   else "\n".join(IDEAS[k] for k in list(IDEAS)[:2]))
        render_var = tk.BooleanVar(value=True)
        r = tk.Frame(box, bg=CARD)
        r.pack(fill="x", pady=(px(12), 0))
        lbl(r, "Сразу собирать готовое видео", FN.small, MUTED).pack(side="left", padx=(0, px(10)))
        Toggle(r, render_var).pack(side="left")
        info = lbl(box, "", FN.small, GOLD_TXT)
        info.pack(anchor="w", pady=(px(10), 0))

        def lines():
            return [x.strip() for x in txt.get("1.0", "end").splitlines() if x.strip()]

        def upd(*a):
            n = len(lines())
            per = estimate_cost(int(self.n_var.get()), self.voice_value().startswith("openai:"))
            info.configure(text=f"Идей: {n}. Примерно {per} за видео, всего порядка "
                               f"${n * float(per.strip('~$') or 0):.2f}" if per != "н/д" else "")
        txt.bind("<KeyRelease>", upd)
        upd()

        def start():
            ideas = lines()
            if not ideas:
                return
            if not self.license_gate():
                return
            akey, okey = self.akey.get().strip(), self.okey.get().strip()
            if not (akey and okey):
                messagebox.showerror("Ошибка", "Заполните оба ключа API в окне «Ключи API» (кнопка вверху).")
                return
            dlg.destroy()
            n, voice, lang = int(self.n_var.get()), self.voice_value(), self.lang_var.get()
            style = self.style_value()
            st = self.current_settings() if render_var.get() else None

            def check():
                lic, _, left = lic_status()
                return (True, "") if (lic or left > 0) else (False, "пробные видео закончились")

            def per_done(folder):
                if not lic_status()[0]:
                    trial_use()

            tone, pace = self.tone, self.pace_var.get()
            self.bg(lambda: run_batch(ideas, n, voice, akey, okey, self.log, lang, style, st,
                                      check, per_done, tone, pace),
                    lambda res: (self.refresh_license(), self.refresh_costs(),
                                 messagebox.showinfo("Пакет", f"Готово видео: {len(res)}.\n"
                                                     f"Папка: {OUT_ROOT}"),
                                 open_path(OUT_ROOT)), self.gen_btn)
        RBtn(box, "Запустить пакет", start, variant="primary", height=44, pad=26).pack(
            anchor="w", pady=(px(14), 0))
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx() + px(160)}+{self.winfo_rooty() + px(90)}")

    # ---- сценарист
    def show_writer(self):
        dlg = tk.Toplevel(self)
        dlg.title("Сценарист")
        dlg.configure(bg=CARD)
        dlg.transient(self)
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(26), pady=px(22))
        lbl(box, "ИИ-сценарист", FN.h2).pack(anchor="w")
        mode = tk.StringVar(value="ideas")
        Segmented(box, ["ideas", "series", "dev", "ref", "channel"], mode,
                  {"ideas": "Идеи", "series": "Серия", "dev": "Развить идею",
                   "ref": "По ссылке на видео", "channel": "Анализ канала"}).pack(anchor="w", pady=(px(8), px(8)))
        hint = lbl(box, "", FN.small, MUTED, wraplength=px(620), justify="left")
        hint.pack(anchor="w")
        src = make_entry(box)
        src.pack(fill="x", pady=(px(8), 0), ipady=px(7))
        row = tk.Frame(box, bg=CARD)
        row.pack(fill="x", pady=(px(10), 0))
        mins = tk.IntVar(value=3)
        len_box = tk.Frame(row, bg=CARD)
        len_box.pack(side="left", padx=(0, px(14)))
        lbl(len_box, "Длина видео", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        Stepper(len_box, mins, 1, 10, fmt=lambda v: f"{int(v)} мин").pack(side="left")
        Segmented(len_box, ["calm", "dynamic", "action"], self.pace_var,
                  {"calm": "Спокойный", "dynamic": "Динамичный", "action": "Экшен"}).pack(
            side="left", padx=(px(10), 0))
        cnt = tk.IntVar(value=10)
        cnt_box = tk.Frame(row, bg=CARD)
        cnt_lbl = lbl(cnt_box, "Сколько", FN.small, MUTED)
        cnt_lbl.pack(side="left", padx=(0, px(8)))
        Stepper(cnt_box, cnt, 3, 15).pack(side="left")
        go = RBtn(row, "Придумать идеи", None, variant="primary", height=38, width=px(200), pad=0)
        go.pack(side="right")
        cnt_box.pack(side="left")
        plan_lbl = lbl(box, "", FN.small, GOLD_TXT, wraplength=px(620), justify="left")
        plan_lbl.pack(anchor="w", pady=(px(8), 0))
        state = {"ref": None}
        lb = tk.Listbox(box, height=9, width=86, bg="#1A1A1F", fg=TEXT, bd=0,
                        highlightthickness=1, highlightbackground=BORDER, font=FN.base,
                        selectmode="extended", activestyle="none",
                        selectbackground=ACCENT, selectforeground=ON_ACCENT)
        out = make_text(box, 9)
        out.configure(width=86)
        sty_box = tk.Frame(box, bg=CARD)
        lbl(sty_box, "Рисовка образца (стиль картинок, можно править)", FN.small_b,
            GOLD_TXT).pack(anchor="w", pady=(0, px(4)))
        sty = make_text(sty_box, 3)
        sty.configure(width=86)
        sty.pack(fill="x")
        items = []
        res = tk.Frame(box, bg=CARD)
        res.pack(fill="both", expand=True, pady=(px(12), 0))
        info = lbl(box, "", FN.small, GOLD_TXT, wraplength=px(620), justify="left")
        info.pack(anchor="w", pady=(px(8), 0))
        bt = tk.Frame(box, bg=CARD)
        bt.pack(fill="x", pady=(px(10), 0))

        def listy():
            return mode.get() in ("ideas", "series", "channel")

        def plan():
            ref = state["ref"] or {}
            code = LANGS[self.lang_var.get()][1]
            return plan_frames(mins.get(), self.pace_var.get(), code, ref.get("wpm") or None)

        def upd_plan(*a):
            pl = plan()
            txt = (f"Для видео на {mins.get()} мин нужно около {pl['frames']} кадров "
                   f"(кадр примерно {pl['sec_per_frame']:.0f} с) и текст около {pl['words']} слов.")
            if self.pace_var.get() in ("dynamic", "action"):
                txt += " В этом ритме точное число кадров подбирается автоматически по тексту."
            if pl["capped"]:
                txt += " Это максимум программы: для более длинного ролика делайте несколько частей."
            if state["ref"] and state["ref"].get("seconds"):
                txt += (f" Образец идёт {state['ref']['seconds'] / 60:.1f} мин, темп речи "
                        f"{state['ref'].get('wpm') or '?'} слов/мин.")
            plan_lbl.configure(text=txt)
        mins.trace_add("write", upd_plan)
        self.pace_var.trace_add("write", lambda *a: alive() and upd_plan())

        def sync(*a):
            m = mode.get()
            hint.configure(text={
                "ideas": "Тема или ниша: получите список идей с цепляющими названиями.",
                "series": "Тема серии: получите связанные эпизоды с одним миром и героями. "
                          "Дальше их можно отправить в пакет.",
                "dev": "Грубая идея (можно по-русски): сценарист превратит её в проработанный план "
                       "с героями, хуком, поворотом и концовкой.",
                "ref": "Ссылка на видео YouTube. Сценарист возьмёт название и субтитры, поймёт, "
                       "почему оно цепляет, и составит задание на НОВУЮ оригинальную историю. "
                       "Само видео не скачивается и не копируется.",
                "channel": "Ссылка на канал YouTube (youtube.com/@имя). Программа возьмёт его "
                           "последние видео с просмотрами, покажет, что заходит лучше всего, и "
                           "предложит новые оригинальные темы и названия в том же духе."}[m])
            cnt.set(5 if m == "series" else 10)
            cnt_box.pack_forget()
            if m in ("ideas", "series", "channel"):
                cnt_box.pack(side="left")
            src.delete(0, "end")
            if m == "dev":
                src.insert(0, " ".join(self.topic.get("1.0", "end").split())[:300])
            go.configure(text={"ideas": "Придумать идеи", "series": "Придумать серию",
                               "dev": "Развить идею", "ref": "Разобрать видео",
                               "channel": "Разобрать канал"}[m])
            lb.pack_forget()
            out.pack_forget()
            sty_box.pack_forget()
            if m == "ref":
                sty_box.pack(in_=res, fill="x", pady=(0, px(8)))
                sty_box.lift()
                sty.lift()
            (lb if listy() else out).pack(in_=res, fill="both", expand=True)
            (lb if listy() else out).lift()
            upd_plan()
            send.configure(state="normal")
            batch.pack_forget()
            if listy():
                batch.pack(side="left", padx=(px(8), 0))
            info.configure(text="")
        send = RBtn(bt, "В поле истории", None, variant="secondary", height=38, pad=16)
        send.pack(side="left")
        batch = RBtn(bt, "Все в пакет", None, variant="secondary", height=38, pad=16)
        RBtn(bt, "Закрыть", dlg.destroy, variant="ghost", height=38, pad=14).pack(side="right")

        def alive():
            try:
                return dlg.winfo_exists()
            except tk.TclError:
                return False

        def fill_list(r):
            items[:] = r
            lb.delete(0, "end")
            for i, it in enumerate(r, 1):
                lb.insert("end", f"{it['title'] or i}  —  {it['hook']}")
            lb.selection_set(0)
            info.configure(text=f"Готово: {len(r)}. Выберите строку и нажмите «В поле истории».")

        def fill_text(t):
            out.delete("1.0", "end")
            out.insert("1.0", t)
            info.configure(text="Можно поправить текст. Затем «В поле истории».")

        def run():
            akey = self.akey.get().strip()
            if not akey:
                messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API» (кнопка вверху).")
                return
            m, q, n = mode.get(), src.get().strip(), int(cnt.get())
            lang_name, tone = LANGS[self.lang_var.get()][0], self.tone
            if not q:
                messagebox.showinfo("Сценарист", "Заполните поле выше.")
                return
            info.configure(text="Сценарист думает…")

            def work():
                if m in ("ideas", "series"):
                    return generate_ideas(akey, q, n, lang_name, m == "series", tone)
                if m == "dev":
                    return develop_idea(akey, q, lang_name, tone)
                if m == "channel":
                    return analyze_channel(akey, q, n, lang_name, tone)
                ref = fetch_reference(q)
                data = reference_brief(akey, ref, lang_name, tone)
                try:
                    style = reference_style(akey, ref["id"])
                except Exception as e:
                    style = ""
                    self.log(f"Рисовку образца разобрать не удалось: {str(e)[:100]}")
                note = ("" if ref.get("text") else
                        "(Субтитры недоступны, разбор сделан только по названию.)\n\n")
                return {"brief": note + data["brief"], "pace": data["pace"], "style": style,
                        "ref": ref}

            def done(r):
                self.refresh_costs()
                if alive() and mode.get() == m:
                    if m == "ref":
                        state["ref"] = r["ref"]
                        if r["pace"]:
                            self.pace_var.set(r["pace"])
                        sty.delete("1.0", "end")
                        sty.insert("1.0", r["style"])
                        fill_text(r["brief"])
                        upd_plan()
                    elif m == "channel":
                        fill_list(r[0])
                        info.configure(text=r[1])
                    else:
                        (fill_list if listy() else fill_text)(r)
            self.bg(work, done, go)

        def to_topic():
            if listy():
                ix = lb.curselection()
                if not ix:
                    return
                self.set_topic(items[ix[0]]["prompt"])
            else:
                t = out.get("1.0", "end").strip()
                if not t:
                    return
                self.set_topic(t)
                st_txt = sty.get("1.0", "end").strip() if mode.get() == "ref" else ""
                if st_txt:
                    self.set_custom_style(st_txt)
            pl = plan()
            self.n_var.set(pl["frames"])
            self.log(f"Сценарист: видео {mins.get()} мин, кадров {pl['frames']}"
                     + (", рисовка взята с образца" if mode.get() == "ref" and st_txt else ""))
            dlg.destroy()
            self.show_page("create")

        def to_batch():
            if not items:
                return
            ix = lb.curselection()
            chosen = [items[i]["prompt"] for i in ix] if len(ix) > 1 else \
                [it["prompt"] for it in items]
            self.n_var.set(plan()["frames"])
            dlg.destroy()
            self.show_batch(chosen)
        go.configure(command=run)
        send.configure(command=to_topic)
        batch.configure(command=to_batch)
        mode.trace_add("write", sync)
        sync()
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx() + px(120)}+{self.winfo_rooty() + px(50)}")

    def show_improve(self):
        if not self.need_project():
            return
        self.apply_fields()
        proj, folder = self.proj, self.folder
        dlg = tk.Toplevel(self)
        dlg.title("Улучшить сценарий")
        dlg.configure(bg=CARD)
        dlg.transient(self)
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(26), pady=px(22))
        lbl(box, "Улучшить сценарий", FN.h2).pack(anchor="w")
        lbl(box, "Работает Claude (ключ Anthropic). Изменённые сцены озвучатся заново при "
                 "сборке.", FN.small, MUTED, wraplength=px(640), justify="left").pack(
            anchor="w", pady=(px(2), px(10)))

        def alive():
            try:
                return dlg.winfo_exists()
            except tk.TclError:
                return False

        def need_key():
            if not self.akey.get().strip():
                messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API» (кнопка вверху).")
                return False
            return True
        lang_name = LANGS.get(proj.get("lang"), LANGS["Английский (США)"])[0]
        title, tone = proj.get("title") or "", proj.get("tone", "")

        lbl(box, "1. ИИ-редактор", FN.bold).pack(anchor="w")
        lbl(box, "Находит скучные и затянутые места, слабый хук и провисания в середине, "
                 "переписывает их и следит, чтобы в 25-30% сцен была интрига «а что дальше?».",
            FN.small, MUTED, wraplength=px(640), justify="left").pack(anchor="w", pady=(0, px(6)))
        ed_btn = RBtn(box, "Проверить и переписать слабые места", None, variant="primary",
                      height=38, pad=18)
        ed_btn.pack(anchor="w")
        rep_t = make_text(box, 6)
        rep_t.configure(width=86)
        rep_t.pack(fill="x", pady=(px(8), px(14)))

        tk.Frame(box, bg=BORDER, height=1).pack(fill="x", pady=(0, px(12)))
        lbl(box, "2. Хук первых 3-5 секунд", FN.bold).pack(anchor="w")
        lbl(box, "5 вариантов начала: шокирующий факт, вопрос, холодное начало посреди "
                 "действия и другие. Выберите лучший, он заменит текст сцены 1.", FN.small,
            MUTED, wraplength=px(640), justify="left").pack(anchor="w", pady=(0, px(6)))
        hk_row = tk.Frame(box, bg=CARD)
        hk_row.pack(fill="x")
        hk_btn = RBtn(hk_row, "Придумать 5 хуков", None, variant="primary", height=38, pad=18)
        hk_btn.pack(side="left")
        use_btn = RBtn(hk_row, "Подставить в сцену 1", None, variant="secondary", height=38,
                       pad=16)
        use_btn.pack(side="left", padx=(px(8), 0))
        lb = tk.Listbox(box, height=5, width=86, bg="#1A1A1F", fg=TEXT, bd=0,
                        highlightthickness=1, highlightbackground=BORDER, font=FN.base,
                        selectmode="browse", activestyle="none",
                        selectbackground=ACCENT, selectforeground=ON_ACCENT)
        lb.pack(fill="x", pady=(px(8), 0))
        hk_t = make_text(box, 4)
        hk_t.configure(width=86)
        hk_t.pack(fill="x", pady=(px(6), 0))
        items = []

        def show_hook(*a):
            ix = lb.curselection()
            if ix and ix[0] < len(items):
                hk_t.delete("1.0", "end")
                hk_t.insert("1.0", items[ix[0]]["text"])
        lb.bind("<<ListboxSelect>>", show_hook)
        RBtn(box, "Закрыть", dlg.destroy, variant="ghost", height=36, pad=14).pack(
            anchor="e", pady=(px(12), 0))

        def run_edit():
            if not need_key():
                return
            scenes = proj["scenes"]
            ak = self.akey.get().strip()
            rep_t.delete("1.0", "end")
            rep_t.insert("1.0", "Редактор читает сценарий…")

            def work():
                return edit_script(ak, scenes, title, lang_name, tone)

            def done(r):
                self.refresh_costs()
                for i, txt in r["changes"].items():
                    sc = proj["scenes"][i]
                    sc["narration"], sc["audio_dirty"], sc["clip_key"] = txt, True, ""
                save_project(folder, proj)
                self.refresh_list(self.cur)
                if self.cur is not None:
                    self.show_scene()
                msg = [r["verdict"] or "Готово."]
                msg.append(f"Переписано сцен: {len(r['changes'])}. Интрига «что дальше»: "
                           f"около {r['suspense']}% сцен.")
                msg += r["notes"]
                if alive():
                    rep_t.delete("1.0", "end")
                    rep_t.insert("1.0", "\n".join(msg))
                self.log(f"Редактор: переписано сцен {len(r['changes'])}")
            self.bg(work, done, ed_btn)

        def run_hooks():
            if not need_key():
                return
            ak = self.akey.get().strip()

            def work():
                return hook_options(ak, proj["scenes"], title, lang_name, tone)

            def done(r):
                self.refresh_costs()
                if not alive():
                    return
                items[:] = r
                lb.delete(0, "end")
                for h in r:
                    lb.insert("end", f"{h['kind']}:  {h['text'][:80]}")
                lb.selection_set(0)
                show_hook()
            self.bg(work, done, hk_btn)

        def use_hook():
            ix = lb.curselection()
            txt = hk_t.get("1.0", "end").strip()
            if not ix or not txt:
                return
            sc = proj["scenes"][0]
            sc["narration"], sc["audio_dirty"], sc["clip_key"] = txt, True, ""
            save_project(folder, proj)
            self.refresh_list(self.cur)
            if self.cur is not None:
                self.show_scene()
            self.log("Хук подставлен в сцену 1")
        ed_btn.configure(command=run_edit)
        hk_btn.configure(command=run_hooks)
        use_btn.configure(command=use_hook)
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx() + px(120)}+{self.winfo_rooty() + px(30)}")

    # ---- шаблоны
    def music_label(self):
        p = self.music.get()
        for k, f in MUSIC_LIB.items():
            if f and p and Path(p).name == f:
                return k
        return ""

    def template_from_ui(self, name, desc=""):
        return {"name": name, "description": desc, "style": self.style_var.get(),
                "lang": self.lang_var.get(), "scenes": int(self.n_var.get()),
                "look": LOOKS.get(self.look_var.get(), ""), "grain": bool(self.grain.get()),
                "vignette": bool(self.vignette.get()), "sfx_on": bool(self.sfx_on.get()),
                "music": self.music_label(),
                "sub_style": SUB_STYLES.get(self.sub_style_var.get(), "shorts"),
                "sub_color": self.sub_color_var.get(),
                "vertical": self.fmt_var.get() == "9:16", "tone": self.tone,
                "style_text": self.custom_style.get("1.0", "end").strip()}

    def apply_template(self, t):
        if t.get("style_text"):
            self.set_custom_style(t["style_text"])
        elif t.get("style") in STYLES:
            self.style_var.set(t["style"])
        if t.get("lang") in LANGS:
            self.lang_cb.set(t["lang"])
            self.on_lang()
        if "scenes" in t:
            self.n_var.set(t["scenes"])
        if "look" in t:
            self.look_var.set(next((k for k, v in LOOKS.items() if v == t["look"]),
                                   "Без обработки"))
        for key, var in (("grain", self.grain), ("vignette", self.vignette),
                         ("sfx_on", self.sfx_on)):
            if key in t:
                var.set(t[key])
        if "music" in t:
            f = MUSIC_LIB.get(t["music"], "")
            self.music.set(str(HERE / "music" / f) if f else "")
        for lab, code in SUB_STYLES.items():
            if code == t.get("sub_style"):
                self.sub_style_var.set(lab)
        if t.get("sub_color") in SUB_COLORS:
            self.sub_color_var.set(t["sub_color"])
        if "vertical" in t:
            self.fmt_var.set("9:16" if t["vertical"] else "16:9")
        if t.get("topic"):
            self.set_topic(t["topic"])
        self.tone = t.get("tone", "")
        self.tpl_name = t.get("name", "")
        self.tpl_lbl.configure(text=f"Шаблон: {self.tpl_name}" if self.tpl_name else "")
        self.update_estimate()

    def show_templates(self):
        dlg = tk.Toplevel(self)
        dlg.title("Шаблоны")
        dlg.configure(bg=CARD)
        dlg.transient(self)
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(26), pady=px(22))
        lbl(box, "Каталог шаблонов", FN.h2).pack(anchor="w")
        lbl(box, "Шаблон сразу задаёт стиль, язык, цвет, звук, музыку, субтитры и жанр "
                 "сценария. Загрузите готовый файл .nbstpl или сохраните свой.",
            FN.small, MUTED, wraplength=px(560), justify="left").pack(anchor="w", pady=(px(2), px(10)))
        names = tk.StringVar()
        cb = ttk.Combobox(box, textvariable=names, state="readonly", width=46,
                          style="Dark.TCombobox", font=FN.base)
        cb.pack(anchor="w")
        desc = lbl(box, "", FN.small, GOLD_TXT, wraplength=px(560), justify="left")
        desc.pack(anchor="w", pady=(px(8), px(2)))
        det = lbl(box, "", FN.tiny, DIM, wraplength=px(560), justify="left")
        det.pack(anchor="w")
        tpl = {}

        def refresh(select=None):
            tpl.clear()
            tpl.update(all_templates())
            cb.configure(values=list(tpl))
            cb.set(select if select in tpl else next(iter(tpl)))
            show()

        def show(*a):
            t = tpl.get(names.get())
            if not t:
                return
            desc.configure(text=t.get("description", ""))
            bits = [t.get("style", ""), t.get("lang", ""), f"{t.get('scenes', '')} сцен",
                    "9:16" if t.get("vertical") else "16:9",
                    next((k for k, v in LOOKS.items() if v == t.get("look", "")), "")]
            det.configure(text="  ·  ".join(b for b in bits if b and b != "Без обработки"))
        cb.bind("<<ComboboxSelected>>", show)

        def apply():
            t = tpl.get(names.get())
            if t:
                self.apply_template(t)
                self.log(f"Шаблон «{t['name']}» применён. Проверьте идею и нажмите «Создать сцены».")
                dlg.destroy()
                self.show_page("create")

        def save_cur():
            name = simpledialog.askstring("Новый шаблон", "Название шаблона:", parent=dlg)
            if not name or not name.strip():
                return
            desc_ = simpledialog.askstring("Новый шаблон", "Короткое описание (по желанию):",
                                           parent=dlg) or ""
            t = install_template(self.template_from_ui(name.strip(), desc_))
            refresh(t["name"])

        def export():
            t = tpl.get(names.get())
            if not t:
                return
            f = filedialog.asksaveasfilename(defaultextension=".nbstpl", initialfile=f"{t['name']}.nbstpl",
                                             filetypes=[("Шаблон NBS", "*.nbstpl")], parent=dlg)
            if f:
                save_template_file(f, t)
                self.log(f"Шаблон сохранён в файл: {f}")

        def imp():
            f = filedialog.askopenfilename(filetypes=[("Шаблон NBS", "*.nbstpl *.json")],
                                           parent=dlg)
            if not f:
                return
            try:
                t = install_template(json.loads(Path(f).read_text(encoding="utf-8")))
            except Exception as e:
                messagebox.showerror("Шаблон", f"Не удалось загрузить файл: {str(e)[:120]}")
                return
            refresh(t["name"])
        RBtn(box, "Применить шаблон", apply, variant="primary", height=42, pad=22).pack(
            anchor="w", pady=(px(14), 0))
        r2 = tk.Frame(box, bg=CARD)
        r2.pack(fill="x", pady=(px(12), 0))
        RBtn(r2, "Сохранить мои настройки как шаблон…", save_cur, variant="secondary",
             height=34, pad=14, font=FN.small_b).pack(side="left")
        RBtn(r2, "В файл…", export, variant="ghost", height=34, pad=10,
             font=FN.small_b).pack(side="left", padx=(px(6), 0))
        RBtn(r2, "Загрузить файл…", imp, variant="ghost", height=34, pad=10,
             font=FN.small_b).pack(side="left")
        refresh()
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx() + px(180)}+{self.winfo_rooty() + px(80)}")

    def current_settings(self):
        return {"subs": self.subs.get(), "fade": self.fade.get(), "music": self.music.get(),
                "vol": int(self.vol.get()), "vertical": self.fmt_var.get() == "9:16",
                "sub_style": SUB_STYLES.get(self.sub_style_var.get(), "shorts"),
                "sub_color": self.sub_color_var.get(), "sub_font": self.sub_font_var.get(),
                "look": LOOKS.get(self.look_var.get(), ""), "grain": bool(self.grain.get()),
                "vignette": bool(self.vignette.get()), "sfx_on": bool(self.sfx_on.get()),
                "sfx_vol": int(self.sfx_vol.get()), "ai_quality": self.ai_quality(),
                "punch": bool(self.punch.get()), "duck": bool(self.duck.get()),
                "trans": TRANSITIONS.get(self.trans_var.get(), "")}

    def toggle_row(self, parent, title, sub, var):
        r = tk.Frame(parent, bg=CARD)
        r.pack(fill="x", pady=px(7))
        t = tk.Frame(r, bg=CARD)
        t.pack(side="left")
        lbl(t, title, FN.bold).pack(anchor="w")
        lbl(t, sub, FN.small, MUTED).pack(anchor="w")
        Toggle(r, var).pack(side="right")

    def refresh_music(self):
        self.sync_music_cb()
        p = self.music.get()
        name = os.path.basename(p) if p else "Музыка не выбрана"
        if len(name) > 34:
            name = name[:31] + "…"
        self.music_lbl.configure(text=name, fg=TEXT if p else DIM)

    # ---- инфраструктура
    def log(self, msg):
        self.q.put(("log", msg))

    def write_log(self, msg):
        tag = "err" if msg.startswith("ОШИБКА") else "ok" if msg.startswith("ГОТОВО") else "step"
        self.logbox.configure(state="normal")
        self.logbox.insert("end", time.strftime("%H:%M:%S") + "  ", "ts")
        self.logbox.insert("end", msg + "\n", tag)
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    def clear_log(self):
        self.logbox.configure(state="normal")
        self.logbox.delete("1.0", "end")
        self.logbox.configure(state="disabled")

    def poll(self):
        try:
            while not self.q.empty():
                kind, *a = self.q.get()
                if kind == "log":
                    self.write_log(a[0])
                    continue
                done, res, err, btn = a
                self.busy = max(self.busy - 1, 0)
                if btn:
                    btn.configure(state="normal")
                if err:
                    self.write_log(f"ОШИБКА: {err}")
                    hint = error_hint(err)
                    if hint:
                        self.logbox.configure(state="normal")
                        self.logbox.insert("end", "          " + hint + "\n", "hint")
                        self.logbox.see("end")
                        self.logbox.configure(state="disabled")
                    self.set_status("Ошибка", BAD)
                elif done:
                    try:
                        done(res)
                    except Exception as e:
                        self.write_log(f"ОШИБКА: {e}")
                if self.busy == 0:
                    self.bar.stop()
                    if not err:
                        self.set_status("Готово", GOOD)
        finally:
            self._tick += 1
            if self._tick % 15 == 0:
                try:
                    self.refresh_costs()
                except Exception:
                    pass
            self.after(200, self.poll)
        self.after(2500, self._ffmpeg_check)

    def bg(self, work, done=None, btn=None):
        CUR["fkey"] = self.fkey.get().strip()
        if btn:
            btn.configure(state="disabled")
        self.busy += 1
        self.set_status("Работаю…", ACCENT_H)
        self.bar.start()

        def go():
            try:
                res, err = work(), None
            except Exception as e:
                res, err = None, e
            self.q.put(("done", done, res, err, btn))
        threading.Thread(target=go, daemon=True).start()

    def keys_ok(self, need_openai=True):
        if need_openai and not self.okey.get().strip():
            messagebox.showerror("Ошибка", "Вставьте ключ OpenAI в окне «Ключи API» (кнопка вверху).")
            self.show_settings()
            return False
        return True

    def fal_ok(self):
        if not self.fkey.get().strip():
            messagebox.showerror("Ошибка", "Для этого вставьте ключ fal.ai в окне «Ключи API» "
                                           "(fal.ai > Dashboard > Keys).")
            self.show_settings()
            return False
        return True

    # ---- создание и загрузка проекта
    def on_generate(self):
        akey, okey = self.akey.get().strip(), self.okey.get().strip()
        topic = self.topic.get("1.0", "end").strip()
        if not (akey and okey and topic):
            messagebox.showerror("Ошибка", "Заполните оба ключа API и опишите историю.")
            return
        if not self.license_gate():
            return
        voice, n = self.voice_value(), int(self.n_var.get())
        lang, style = self.lang_var.get(), self.style_value()
        tone, pace = self.tone, self.pace_var.get()
        if not self.cost_confirm(n, voice.startswith("openai:"), pace):
            return
        self.bg(lambda: build_project(topic, n, voice, akey, okey, self.log, lang, style, tone,
                                      pace),
                self.after_generate, self.gen_btn)

    def budget_limit(self):
        try:
            return float(app_settings().get("budget_warn", 1.0) or 0)
        except (TypeError, ValueError):
            return 1.0

    def cost_confirm(self, n, premium, pace):
        """Перед запуском: показать цену и спросить, если голос платный или цена выше лимита."""
        parts = estimate_parts(n, premium, pace)
        if not parts:
            return True
        tot, lim = sum(parts), self.budget_limit()
        over = lim > 0 and tot > lim
        if not (premium or over):
            return True
        msg = (f"Примерная цена видео: ${tot:.2f}\n\n"
               f"  картинки: ${parts[0]:.2f}  ({n + 1} шт.)\n"
               f"  озвучка OpenAI: ${parts[1]:.2f}\n"
               f"  сценарий Claude: ~${parts[2]:.2f}\n\n")
        if over:
            msg += f"Это больше вашего лимита ${lim:.2f} (его можно изменить в «Ключи API»).\n"
        msg += ("Совет: основная цена идёт на картинки, а не на голос. Голоса Microsoft бесплатны, "
                "а любой голос можно заранее послушать кнопкой «Слушать».\n\nЗапустить?")
        return messagebox.askyesno("Цена видео", msg)

    def after_generate(self, r):
        if not lic_status()[0]:
            trial_use()
        self.refresh_license()
        self.load(*r)
        self.show_page("editor")

    def on_open(self):
        p = filedialog.askdirectory(initialdir=OUT_ROOT if OUT_ROOT.exists() else Path.home(),
                                    title="Выберите папку проекта")
        if not p:
            return
        pj = Path(p) / "project.json"
        if not pj.exists():
            messagebox.showerror("Ошибка", "В этой папке нет файла project.json.")
            return
        self.load(Path(p), json.loads(pj.read_text(encoding="utf-8")))
        self.show_page("editor")

    def load(self, folder, proj):
        self.folder, self.proj, self.cur = folder, proj, None
        st = proj.get("settings", {})
        self.subs.set(st.get("subs", True))
        self.fade.set(st.get("fade", True))
        mus = st.get("music", "")
        if mus and not Path(mus).exists() and (HERE / "music" / Path(mus).name).exists():
            mus = str(HERE / "music" / Path(mus).name)
        self.music.set(mus)
        self.vol.set(st.get("vol", 15))
        self.fmt_var.set("9:16" if st.get("vertical") else "16:9")
        for lab, code in SUB_STYLES.items():
            if code == st.get("sub_style", "shorts"):
                self.sub_style_var.set(lab)
        if st.get("sub_color") in SUB_COLORS:
            self.sub_color_var.set(st["sub_color"])
        if st.get("sub_font") in SUB_FONTS:
            self.sub_font_var.set(st["sub_font"])
        self.look_var.set(next((k for k, v in LOOKS.items() if v == st.get("look", "")),
                               "Без обработки"))
        self.grain.set(bool(st.get("grain")))
        self.vignette.set(bool(st.get("vignette")))
        self.sfx_on.set(st.get("sfx_on", True))
        self.sfx_vol.set(st.get("sfx_vol", 30))
        self.punch.set(bool(st.get("punch")))
        self.duck.set(bool(st.get("duck", True)))
        self.trans_var.set(next((k for k, v in TRANSITIONS.items() if v == st.get("trans", "")),
                                "Жёсткая склейка"))
        self.ai_q.set(next((k for k, v in AI_QUALITY_LABELS.items()
                            if v == st.get("ai_quality", "eco")), "Эконом (~$0.15 за сцену)"))
        CUR["folder"] = folder
        if proj.get("voice"):
            self.set_voice_value(proj["voice"], proj.get("lang"))
        self.title_lbl.configure(text=proj.get("title") or "Без названия")
        self.empty.place_forget()
        self.load_character()
        self.load_publish()
        self.refresh_list(0 if proj["scenes"] else None)
        if proj["scenes"]:
            self.cur = 0
            self.show_scene()
        else:
            self.clear_scene_view()

    # ---- логика монтажа
    def scene(self):
        if self.proj and self.cur is not None and self.cur < len(self.proj["scenes"]):
            return self.proj["scenes"][self.cur]
        return None

    def refresh_list(self, select=None):
        scenes = self.proj["scenes"] if self.proj else []
        self.slist.set_scenes(scenes, self.folder)
        n = len(scenes)
        self.count_lbl.configure(text=f"{n} {plural(n, 'сцена', 'сцены', 'сцен')}")
        if select is not None and scenes:
            self.slist.select(select)

    def clear_scene_view(self):
        self.t_narr.delete("1.0", "end")
        self.t_prompt.delete("1.0", "end")
        self.show_preview()

    def sync_effect_cb(self):
        v = self.effect_var.get()
        if v in EFFECTS:
            self.eff_cb.current(EFFECTS.index(v))

    def vary_camera(self):
        if not self.proj or not self.proj["scenes"]:
            return
        self.apply_fields()
        for i, s in enumerate(self.proj["scenes"]):
            s["effect"] = EFFECT_CYCLE[i % len(EFFECT_CYCLE)]
        save_project(self.folder, self.proj)
        self.refresh_list(self.cur)
        self.show_scene()
        self.log("ГОТОВО: камера в сценах чередуется (наезд, отъезд, панорамы)")

    def auto_apply(self):
        if not self._loading and self.scene():
            self.apply_fields()

    def show_scene(self):
        s = self.scene()
        if not s:
            return
        self._loading = True
        try:
            self.t_narr.delete("1.0", "end")
            self.t_narr.insert("1.0", s["narration"])
            self.t_prompt.delete("1.0", "end")
            self.t_prompt.insert("1.0", s["image_prompt"])
            self.effect_var.set(s["effect"])
            self.dur_var.set(float(s.get("duration") or 0))
            self.sfx_var.set(next((k for k, v in SFX_LIB.items() if v == s.get("sfx", "")),
                                  "Без звука"))
            self.mood_scene.set(next((k for k, v in MOODS.items() if v == s.get("mood", "")),
                                     "Обычный"))
            vals = voices_for(self.lang_var.get())
            self.voice_scene_cb.configure(values=["Как у диктора"] + list(vals))
            self.voice_scene.set(next((k for k, v in vals.items() if v == s.get("voice", "")),
                                      "Как у диктора"))
            self.tempo_var.set(int(s.get("rate", 0) or 0))
            self.pitch_var.set(int(s.get("pitch", 0) or 0))
            self.key_btn.configure(variant="seg_on" if s.get("key") else "seg_off")
            self.talk_btn.configure(variant="seg_on" if s.get("talk") else "seg_off")
            self.hit_btn.configure(variant="seg_on" if s.get("hit") else "seg_off")
            self.info_btn.configure(variant="seg_on" if (info_active(s) or s.get("hl")
                                                         or s.get("fx")) else "seg_off")
            self.motion.delete(0, "end")
            self.motion.insert(0, s.get("motion", ""))
            self.ai_var.set(bool(s.get("ai")))
        finally:
            self._loading = False
        self.rebuild_scene_cast()
        self.show_preview()

    def rebuild_scene_cast(self):
        for w in self.cast_row.winfo_children():
            w.destroy()
        s = self.scene()
        cast = migrate_cast(self.proj) if self.proj else []
        if not s or not cast:
            lbl(self.cast_row, "героев нет", FN.tiny, DIM).pack(side="left")
            return
        on = {h["id"] for h in scene_heroes(self.proj, s)}
        for h in cast:
            RBtn(self.cast_row, h["name"] or "?", lambda hid=h["id"]: self.toggle_scene_hero(hid),
                 variant="seg_on" if h["id"] in on else "seg_off", height=26, pad=10,
                 font=FN.small_b).pack(side="left", padx=(0, px(5)))

    def toggle_key(self):
        s = self.scene()
        if not s:
            return
        s["key"] = not s.get("key", False)
        save_project(self.folder, self.proj)
        self.key_btn.configure(variant="seg_on" if s["key"] else "seg_off")

    def toggle_talk(self):
        s = self.scene()
        if not s:
            return
        s["talk"] = not s.get("talk", False)
        save_project(self.folder, self.proj)
        self.talk_btn.configure(variant="seg_on" if s["talk"] else "seg_off")

    def show_director(self):
        if not self.need_project():
            return
        dlg = tk.Toplevel(self)
        dlg.title("ИИ-режиссёр")
        dlg.configure(bg=CARD)
        dlg.transient(self)
        dlg.resizable(False, False)
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(26), pady=px(22))
        lbl(box, "ИИ-режиссёр", FN.h2).pack(anchor="w")
        lbl(box, "Claude читает все сцены и сам расставляет звуки того, что происходит в кадре "
                 "(бег, одышка, шаги зомби, стоны, вода) и инфографику: подписи, таймеры, "
                 "счётчики и выделение слов. Появление инфографики идёт со звуком. Потом всё "
                 "можно поправить кнопкой «инфо» в каждой сцене.", FN.small, MUTED,
            wraplength=px(520), justify="left").pack(anchor="w", pady=(px(4), px(12)))
        v_info, v_snd, v_ai = tk.BooleanVar(value=True), tk.BooleanVar(value=True), tk.BooleanVar(value=False)
        for var, title, sub in (
                (v_info, "Инфографика", "Подписи, таймер, счётчик (картинки смотрит Claude, около 1 цента за сцену)"),
                (v_snd, "Звуки действий", "Встроенные звуки, бесплатно"),
                (v_ai, "Звуки от ИИ для необычного", "Платно через fal.ai, нужен ключ; по умолчанию выключено")):
            self.toggle_row(box, title, sub, var)
        res = lbl(box, "", FN.small, GOOD, wraplength=px(520), justify="left")
        res.pack(anchor="w", pady=(px(8), 0))
        bt = tk.Frame(box, bg=CARD)
        bt.pack(fill="x", pady=(px(14), 0))
        go = RBtn(bt, "Расставить по всему ролику", lambda: run(), variant="primary", height=40,
                  pad=22)
        go.pack(side="left")
        RBtn(bt, "Закрыть", dlg.destroy, variant="ghost", height=40, pad=16).pack(side="right")

        def run():
            akey = self.akey.get().strip()
            if not akey:
                messagebox.showerror("Ошибка", "Нужен ключ Anthropic (кнопка «Ключи API»).")
                return
            if v_ai.get() and not self.fkey.get().strip():
                messagebox.showerror("Ошибка", "Для звуков ИИ нужен ключ fal.ai.")
                return
            self.apply_fields()
            proj, folder = self.proj, self.folder
            a, b, c = v_info.get(), v_snd.get(), v_ai.get()
            res.configure(text="Режиссёр работает…")
            self.bg(lambda: ai_director(akey, proj, folder, a, b, c, self.log),
                    lambda r: (res.configure(text=f"Готово: инфографика в {r[0]} сценах, звуки в {r[1]}."),
                               self.refresh_costs(), self.show_scene()),
                    go)
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx() + px(200)}+{self.winfo_rooty() + px(90)}")

    def show_info_dialog(self):
        s = self.scene()
        if not s:
            return
        info = s.get("info") or {}
        dlg = tk.Toplevel(self)
        dlg.title("Инфографика сцены")
        dlg.configure(bg=CARD)
        dlg.transient(self)
        dlg.resizable(False, False)
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(26), pady=px(22))
        lbl(box, "Инфографика поверх кадра", FN.h2).pack(anchor="w")
        lbl(box, "Рисуется самой программой, без затрат на нейросети. Всё необязательно.",
            FN.small, MUTED).pack(anchor="w", pady=(px(2), px(10)))
        lbl(box, "Подписи с указкой. Одна строка: «ВОДА | 30 40» (где объект: слева 30%, сверху 40%)",
            FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
        t_lab = make_text(box, 4)
        t_lab.configure(width=62)
        t_lab.pack(fill="x")
        t_lab.insert("1.0", labels_to_text(info.get("labels")))

        def row(title):
            r = tk.Frame(box, bg=CARD)
            r.pack(fill="x", pady=(px(10), 0))
            lbl(r, title, FN.small_b).pack(side="left", padx=(0, px(10)))
            return r

        def entry(r, val, w):
            e = make_entry(r)
            e.configure(width=w)
            e.insert(0, str(val or ""))
            e.pack(side="left", padx=(0, px(8)), ipady=px(4))
            return e
        tm = info.get("timer") or {}
        r = row("Таймер")
        lbl(r, "с", FN.small, MUTED).pack(side="left", padx=(0, px(4)))
        e_t1 = entry(r, tm.get("from"), 7)
        lbl(r, "до", FN.small, MUTED).pack(side="left", padx=(0, px(4)))
        e_t2 = entry(r, tm.get("to"), 7)
        lbl(r, "надпись", FN.small, MUTED).pack(side="left", padx=(0, px(4)))
        e_t3 = entry(r, tm.get("label"), 8)
        ct = info.get("counter") or {}
        r = row("Счётчик")
        e_c1 = entry(r, ct.get("label"), 16)
        lbl(r, "от", FN.small, MUTED).pack(side="left", padx=(0, px(4)))
        e_c2 = entry(r, ct.get("from", ""), 5)
        lbl(r, "до", FN.small, MUTED).pack(side="left", padx=(0, px(4)))
        e_c3 = entry(r, ct.get("to", ""), 5)
        e_c4 = entry(r, ct.get("unit"), 6)
        r = row("Выделить слова в субтитрах")
        e_hl = entry(r, s.get("hl", ""), 36)
        lbl(box, "Цифры выделяются сами. Слова через запятую.", FN.tiny, DIM).pack(
            anchor="w", pady=(px(4), 0))
        r = row("Звуки действия")
        e_fx = entry(r, fx_to_text(s.get("fx")), 40)
        lbl(box, "Из списка: " + ", ".join(FX_LABELS) + ". Любое другое описание "
                 "(например: хлопнула дверь) озвучит ИИ по ключу fal.ai, платно.",
            FN.tiny, DIM, wraplength=px(560), justify="left").pack(anchor="w", pady=(px(4), 0))
        bt = tk.Frame(box, bg=CARD)
        bt.pack(fill="x", pady=(px(16), 0))
        ai_btn = RBtn(bt, "ИИ расставит подписи", lambda: auto(), variant="secondary", height=38,
                      pad=16)
        ai_btn.pack(side="left")

        def auto():
            akey = self.akey.get().strip()
            if not akey:
                messagebox.showerror("Ошибка", "Нужен ключ Anthropic (кнопка «Ключи API»).")
                return
            folder = self.folder

            def done(res):
                labs, hl = res
                t_lab.delete("1.0", "end")
                t_lab.insert("1.0", labels_to_text(labs))
                if hl and not e_hl.get().strip():
                    e_hl.insert(0, hl)
                self.refresh_costs()
            self.bg(lambda: auto_info(akey, folder, s), done, ai_btn)

        def num(v):
            v = str(v).strip().replace(",", ".")
            try:
                return float(v) if "." in v else int(v)
            except ValueError:
                return None

        def save(clear=False):
            new = {}
            if not clear:
                labs = text_to_labels(t_lab.get("1.0", "end"))
                if labs:
                    new["labels"] = labs
                if parse_clock(e_t1.get()) is not None and parse_clock(e_t2.get()) is not None:
                    new["timer"] = {"from": e_t1.get().strip(), "to": e_t2.get().strip(),
                                    "label": e_t3.get().strip()}
                a, b = num(e_c2.get() or 0), num(e_c3.get())
                if b is not None and a is not None:
                    new["counter"] = {"label": e_c1.get().strip(), "from": a, "to": b,
                                      "unit": e_c4.get().strip()}
            if new:
                s["info"] = new
            else:
                s.pop("info", None)
            s["hl"] = "" if clear else e_hl.get().strip()
            s["fx"] = [] if clear else text_to_fx(e_fx.get())
            s["clip_key"] = ""
            save_project(self.folder, self.proj)
            self.info_btn.configure(variant="seg_on" if (new or s["hl"] or s["fx"]) else "seg_off")
            dlg.destroy()
        RBtn(bt, "Очистить", lambda: save(True), variant="ghost", height=38, pad=14).pack(
            side="left", padx=(px(8), 0))
        RBtn(bt, "Сохранить", save, variant="primary", height=38, pad=24).pack(side="right")
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx() + px(180)}+{self.winfo_rooty() + px(80)}")

    def toggle_hit(self):
        s = self.scene()
        if not s:
            return
        s["hit"] = not s.get("hit", False)
        s["clip_key"] = ""
        save_project(self.folder, self.proj)
        self.hit_btn.configure(variant="seg_on" if s["hit"] else "seg_off")

    def talk_all(self, btn=None):
        """Делает говорящие кадры (lip-sync) для сцен с пометкой «говорит»."""
        if not self.need_project() or not self.fal_ok() or not self.keys_ok():
            return
        self.apply_fields()
        folder, proj, key = self.folder, self.proj, self.fkey.get().strip()
        okey, voice, cast = self.okey.get().strip(), self.voice_value(), migrate_cast(proj)
        todo = [s for s in proj["scenes"] if s.get("talk") and s["narration"].strip()
                and (folder / "scenes" / f"{s['id']}.png").exists()]
        if not todo:
            messagebox.showinfo("Говорящие кадры", "Отметьте нужные сцены кнопкой «говорит» "
                                                   "в Монтаже (над текстом сцены).")
            return
        est = sum(len(plain_text(s["narration"], cast).split()) / 2.4 for s in todo)
        if not messagebox.askyesno("Говорящие кадры", f"Сцен: {len(todo)}, озвучка примерно "
                                   f"{est:.0f} с, стоимость {lipsync_cost(est)}. Губы будут "
                                   "двигаться под весь голос сцены, поэтому лучше отмечать сцены, "
                                   "где говорит герой. Продолжить?"):
            return
        n = [0]

        def one(s):
            aud = folder / "scenes" / f"{s['id']}.mp3"
            if s.get("audio_dirty") or not aud.exists():
                make_scene_voice(s["narration"].strip(), s.get("voice") or voice, cast, aud, okey,
                                 self.log, tune_str(s))
                s["audio_dirty"] = False
            make_lipsync(key, folder / "scenes" / f"{s['id']}.png", aud, ai_path(folder, s))
            s["ai"], s["clip_key"] = True, ""
            n[0] += 1
            self.log(f"Говорящих кадров: {n[0]}/{len(todo)}")

        def work():
            with ThreadPoolExecutor(2) as ex:
                for f in [ex.submit(one, s) for s in todo]:
                    f.result()

        def after(_):
            save_project(folder, proj)
            self.refresh_list(self.cur)
            if self.cur is not None:
                self.show_scene()
            self.refresh_costs()
            self.log("ГОТОВО: говорящие кадры созданы")
        self.bg(work, after, btn)

    def toggle_scene_hero(self, hid):
        s = self.scene()
        if not s:
            return
        cur = [h["id"] for h in scene_heroes(self.proj, s)]
        s["cast"] = [x for x in cur if x != hid] if hid in cur else cur + [hid]
        save_project(self.folder, self.proj)
        self.rebuild_scene_cast()

    def show_preview(self):
        c = self.preview
        c.delete("all")
        W, H = px(self.pw), px(self.ph)
        s = self.scene()
        p = self.folder / "scenes" / f"{s['id']}.png" if s else None
        if p and p.exists():
            try:
                im = ImageOps.fit(Image.open(p).convert("RGB"), (W, H),
                                  Image.Resampling.LANCZOS)
                self._photo = ImageTk.PhotoImage(im)
                c.create_image(0, 0, anchor="nw", image=self._photo)
            except Exception:
                self._photo = None
        else:
            self._photo = None
            msg = "Картинки пока нет" if s else "Сцена не выбрана"
            c.create_text(W // 2, H // 2 - px(10), text=msg, fill=MUTED, font=FN.h3)
            if s:
                c.create_text(W // 2, H // 2 + px(14), fill=DIM, font=FN.small,
                              text="Нажмите «Нарисовать заново» или «Заменить…»")
        if s:
            total = len(self.proj["scenes"])
            tag = f"Сцена {self.cur + 1} из {total}" + (
                ("  ·  2D-мультфильм" if s.get("anim2d") else "  ·  живой кадр") if has_ai(self.folder, s) else "")
            tw = FN.small_b.measure(tag) + px(22)
            rrect(c, px(12), px(12), px(12) + tw, px(38), px(13), fill="#000000", outline=ACCENT_D)
            c.create_text(px(12) + tw // 2, px(25), text=tag, fill=GOLD_TXT, font=FN.small_b)
            narr = plain_text(self.t_narr.get("1.0", "end").strip() or s["narration"],
                              migrate_cast(self.proj))
            if self.subs.get() and narr and self._photo is not None:
                line = " ".join(narr.split()[:7])
                c.create_text(W // 2 + 1, H - px(34) + 1, text=line, fill="#000000",
                              font=FN.bold, width=W - px(60))
                c.create_text(W // 2, H - px(34), text=line, fill="#FFFFFF", font=FN.bold,
                              width=W - px(60))

    def apply_fields(self):
        s = self.scene()
        if not s:
            return
        narr = self.t_narr.get("1.0", "end").strip()
        if narr != s["narration"]:
            s["audio_dirty"] = True
        s["narration"] = narr
        s["image_prompt"] = self.t_prompt.get("1.0", "end").strip()
        s["effect"] = self.effect_var.get()
        s["sfx"] = SFX_LIB.get(self.sfx_var.get(), "")
        mood = MOODS.get(self.mood_scene.get(), "")
        if mood != s.get("mood", ""):
            s["audio_dirty"] = True
        s["mood"] = mood
        try:
            rate, pitch = int(self.tempo_var.get()), int(self.pitch_var.get())
        except tk.TclError:
            rate, pitch = 0, 0
        vo = voices_for(self.lang_var.get()).get(self.voice_scene.get(), "")
        if (rate, pitch, vo) != (int(s.get("rate", 0) or 0), int(s.get("pitch", 0) or 0),
                                 s.get("voice", "")):
            s["audio_dirty"] = True
        s["rate"], s["pitch"], s["voice"] = rate, pitch, vo
        s["motion"] = self.motion.get().strip()
        want = bool(self.ai_var.get())
        if want and not ai_path(self.folder, s).exists():
            want = False
            self.ai_var.set(False)
            if self._loading is False and not getattr(self, "_ai_quiet", False):
                self.log("Сначала нажмите «Оживить»: у сцены ещё нет живого клипа")
        s["ai"] = want
        try:
            s["duration"] = max(float(self.dur_var.get()), 0)
        except (ValueError, tk.TclError):
            s["duration"] = 0
        save_project(self.folder, self.proj)
        self.slist.refresh_item(self.cur)
        self.show_preview()

    def on_pick(self, i):
        if not self.proj or i >= len(self.proj["scenes"]):
            return
        if self.cur is not None and i != self.cur:
            self.apply_fields()
        self.cur = i
        self.slist.select(i)
        self.show_scene()

    def _swap(self, j):
        self.apply_fields()
        sc = self.proj["scenes"] if self.proj else []
        if self.cur is None or not 0 <= j < len(sc):
            return
        sc[self.cur], sc[j] = sc[j], sc[self.cur]
        self.cur = j
        save_project(self.folder, self.proj)
        self.refresh_list(j)
        self.show_preview()

    def move_up(self):
        if self.cur is not None:
            self._swap(self.cur - 1)

    def move_down(self):
        if self.cur is not None:
            self._swap(self.cur + 1)

    def delete(self):
        if self.cur is None or not messagebox.askyesno("Удаление", "Удалить эту сцену?"):
            return
        del self.proj["scenes"][self.cur]
        save_project(self.folder, self.proj)
        self.cur = min(self.cur, len(self.proj["scenes"]) - 1) if self.proj["scenes"] else None
        self.refresh_list(self.cur)
        if self.cur is not None:
            self.show_scene()
        else:
            self.clear_scene_view()

    def duplicate(self):
        s = self.scene()
        if not s:
            return
        self.apply_fields()
        c = dict(s, id=uuid.uuid4().hex[:8], clip_key="")
        d = self.folder / "scenes"
        for ext in (".png", ".mp3", ".ai.mp4"):
            if (d / f"{s['id']}{ext}").exists():
                shutil.copy(d / f"{s['id']}{ext}", d / f"{c['id']}{ext}")
        self.proj["scenes"].insert(self.cur + 1, c)
        self.cur += 1
        save_project(self.folder, self.proj)
        self.refresh_list(self.cur)
        self.show_scene()

    def add(self):
        if not self.proj:
            messagebox.showinfo("Монтаж", "Сначала создайте или откройте проект.")
            return
        self.apply_fields()
        at = (self.cur + 1) if self.cur is not None else len(self.proj["scenes"])
        self.proj["scenes"].insert(at, new_scene())
        self.cur = at
        save_project(self.folder, self.proj)
        self.refresh_list(at)
        self.show_scene()

    def regen_image(self):
        s = self.scene()
        if not s or not self.keys_ok():
            return
        self.apply_fields()
        if not s["image_prompt"]:
            messagebox.showinfo("Монтаж", "Сначала напишите промпт картинки.")
            return
        key, folder, proj = self.okey.get().strip(), self.folder, self.proj
        idx = self.cur
        self.log("Рисую картинку заново...")

        def done(_):
            self.drop_ai(s)
            save_project(folder, proj)
            self.slist.refresh_item(idx)
            if self.cur == idx:
                self.show_scene()
            self.log("ГОТОВО: картинка обновлена (живой клип нужно сделать заново)")
        refs = char_refs(folder, proj, s)
        self.bg(lambda: make_image(OpenAI(api_key=key), build_prompt(proj, s, bool(refs)),
                                   folder / "scenes" / f"{s['id']}.png", [r for _, r in refs],
                                   self.log), done)

    def drop_ai(self, s):
        ai_path(self.folder, s).unlink(missing_ok=True)
        s["ai"] = False

    def motion_text(self, s):
        return s.get("motion") or f"Animate this scene: {s['image_prompt']}"

    def auto_motion(self):
        s = self.scene()
        if not s or not self.keys_ok(False):
            return
        akey = self.akey.get().strip()
        if not akey:
            messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API» (кнопка вверху).")
            return
        self.apply_fields()
        hint, proj, idx = self.motion.get().strip(), self.proj, self.cur
        item = {"image_prompt": s["image_prompt"], "narration": plain_text(
            s["narration"], migrate_cast(proj)), "hint": hint}

        def work():
            return motion_prompts(akey, [item], proj.get("style", ""))[0]

        def done(r):
            self.refresh_costs()
            if r and self.cur == idx:
                s["motion"] = r
                self.motion.delete(0, "end")
                self.motion.insert(0, r)
                save_project(self.folder, proj)
        self.bg(work, done, self.motion_btn)

    def fill_motions(self, scenes, akey):
        """Для сцен без своего промпта движения просим Claude написать их (одним запросом)."""
        need = [s for s in scenes if not s.get("motion")]
        if not need or not akey:
            return
        cast = migrate_cast(self.proj)
        items = [{"image_prompt": s["image_prompt"],
                  "narration": plain_text(s["narration"], cast), "hint": ""} for s in need]
        try:
            res = motion_prompts(akey, items, self.proj.get("style", ""))
        except Exception as e:
            self.log(f"Промпты движения не получились ({str(e)[:80]}), беру общий")
            return
        for s, r in zip(need, res):
            if r:
                s["motion"] = r
        self.log(f"Промпты движения написаны: {sum(1 for r in res if r)}")

    def animate_scene(self):
        s = self.scene()
        if not s or not self.fal_ok():
            return
        self.apply_fields()
        img = self.folder / "scenes" / f"{s['id']}.png"
        if not img.exists():
            messagebox.showinfo("Монтаж", "Сначала нужна картинка сцены.")
            return
        q = self.ai_quality()
        if not messagebox.askyesno("Оживить кадр", f"Оживить эту сцену (примерно "
                                   f"{ai_clip_cost(1, q)})? Обычно это 1-3 минуты."):
            return
        key, folder, proj, idx = self.fkey.get().strip(), self.folder, self.proj, self.cur
        self.log("Оживляю кадр, это займёт пару минут...")

        def done(_):
            s["ai"] = True
            s["clip_key"] = ""
            save_project(folder, proj)
            self.slist.refresh_item(idx)
            if self.cur == idx:
                self.show_scene()
            self.log("ГОТОВО: кадр ожил")
        akey = self.akey.get().strip()

        def work():
            self.fill_motions([s], akey)
            make_ai_video(key, img, self.motion_text(s), ai_path(folder, s), quality=q)
        self.bg(work, done, self.ai_btn)

    def ai_quality(self):
        return AI_QUALITY_LABELS.get(self.ai_q.get(), "eco")

    def animate_all(self, only_key=False):
        if not self.need_project() or not self.fal_ok():
            return
        self.apply_fields()
        folder, proj, key, q = self.folder, self.proj, self.fkey.get().strip(), self.ai_quality()
        todo = [s for s in proj["scenes"]
                if (folder / "scenes" / f"{s['id']}.png").exists() and not has_ai(folder, s)
                and (s.get("key") or not only_key)]
        if not todo:
            messagebox.showinfo("Монтаж", "Нет сцен для оживления. Ключевые сцены отмечаются "
                                          "звёздочкой ★ в Монтаже." if only_key else
                                          "Все сцены уже живые или нет картинок.")
            return
        if not messagebox.askyesno("Оживить сцены",
                                   f"Будет оживлено сцен: {len(todo)} (примерно "
                                   f"{ai_clip_cost(len(todo), q)}). Это может занять 10-30 минут. "
                                   "Продолжить?"):
            return
        done_n = [0]

        def one(s):
            make_ai_video(key, folder / "scenes" / f"{s['id']}.png", self.motion_text(s),
                          ai_path(folder, s), quality=q)
            s["ai"], s["clip_key"] = True, ""
            done_n[0] += 1
            self.log(f"Оживлено {done_n[0]}/{len(todo)}")

        akey = self.akey.get().strip()

        def work():
            self.fill_motions(todo, akey)
            with ThreadPoolExecutor(3) as ex:
                for f in [ex.submit(one, s) for s in todo]:
                    f.result()

        def after(_):
            save_project(folder, proj)
            self.refresh_list(self.cur)
            if self.cur is not None:
                self.show_scene()
            self.log("ГОТОВО: все сцены оживлены")
        self.bg(work, after, self.ai_all_btn)

    def d2_ready(self):
        if anim2d is None:
            messagebox.showerror("2D-мультфильм", "Не найден файл anim2d.py рядом с программой. "
                                                  "Он должен лежать в одной папке с app.py.")
            return False
        return True

    def d2_vertical(self):
        try:
            return self.fmt_var.get() == "9:16"
        except Exception:
            return False

    def d2_on_cs(self):
        if self.proj is not None:
            self.proj["charstyle"] = INFO_CS_LABELS.get(self.d2_cs_cb.get(), "")

    def anim2d_scene(self):
        s = self.scene()
        if not s or not self.d2_ready():
            return
        self.apply_fields()
        self.d2_on_cs()
        if not s["narration"].strip():
            messagebox.showinfo("2D-мультфильм", "В этой сцене нет текста диктора.")
            return
        akey, folder, proj, idx, vert = self.akey.get().strip(), self.folder, self.proj, self.cur, self.d2_vertical()
        okey_, aibg_ = self.okey.get().strip(), bool(self.d2_aibg.get())
        if aibg_ and not okey_:
            messagebox.showinfo("2D-мультфильм", "Для ИИ-фонов вставьте ключ OpenAI в окне «Ключи API».")
            self.show_settings()
            return
        self.log("Рисую 2D-мультфильм для сцены (10-60 секунд)...")

        def work():
            return make_2d_scenes(folder, proj, [s], akey, vert, self.log, okey_, aibg_)

        def done(_):
            save_project(folder, proj)
            self.slist.refresh_item(idx)
            if self.cur == idx:
                self.show_scene()
            self.log("ГОТОВО: 2D-сцена. Чтобы вернуть обычную картинку, выключите «Живой кадр»")
        self.bg(work, done, self.d2_btn)

    def anim2d_all(self):
        if not self.need_project() or not self.d2_ready():
            return
        self.apply_fields()
        self.d2_on_cs()
        folder, proj, akey, vert = self.folder, self.proj, self.akey.get().strip(), self.d2_vertical()
        okey_, aibg_ = self.okey.get().strip(), bool(self.d2_aibg.get())
        if aibg_ and not okey_:
            messagebox.showinfo("2D-мультфильм", "Для ИИ-фонов вставьте ключ OpenAI в окне «Ключи API».")
            self.show_settings()
            return
        todo = [s for s in proj["scenes"] if s["narration"].strip()]
        if not todo:
            messagebox.showinfo("2D-мультфильм", "Нет сцен с текстом диктора.")
            return
        secs = sum(scene_len(folder, s) for s in todo)
        mins = max(1, int(secs * 0.07 / 60 + 0.5))
        if not messagebox.askyesno("2D-мультфильм", f"Нарисовать 2D-мультфильм для сцен: {len(todo)}.\n"
                                   f"Это бесплатно (только небольшой расход Claude на план анимации), "
                                   f"примерно {mins} мин. работы компьютера. Окно не закрывайте. Продолжить?"):
            return

        def work():
            return make_2d_scenes(folder, proj, todo, akey, vert, self.log, okey_, aibg_)

        def after(_):
            save_project(folder, proj)
            self.refresh_list(self.cur)
            if self.cur is not None:
                self.show_scene()
            self.log("ГОТОВО: 2D-мультфильм нарисован. Теперь собирайте видео как обычно")
        self.bg(work, after, self.d2_all_btn)

    def split_current(self):
        if not self.need_project() or self.cur is None or not self.keys_ok():
            return
        self.apply_fields()
        parts = split_sentences(self.proj["scenes"][self.cur]["narration"])
        if len(parts) < 2:
            messagebox.showinfo("Монтаж", "В этой сцене одна фраза, делить нечего.")
            return
        if not messagebox.askyesno("Разбить сцену", f"Сцена станет {len(parts)} сценами, у каждой "
                                   f"своя картинка (примерно ${(len(parts) - 1) * 0.015:.2f}). "
                                   "Продолжить?"):
            return
        self.run_split([self.cur])

    def split_all(self):
        if not self.need_project() or not self.keys_ok():
            return
        self.apply_fields()
        todo = [i for i, sc in enumerate(self.proj["scenes"])
                if len(split_sentences(sc["narration"])) >= 3]
        if not todo:
            messagebox.showinfo("Монтаж", "Нет сцен, где три фразы и больше.")
            return
        extra = sum(len(split_sentences(self.proj["scenes"][i]["narration"])) - 1 for i in todo)
        if not messagebox.askyesno("Разбить все длинные сцены",
                                   f"Сцен к разбивке: {len(todo)}. Новых картинок: {extra} "
                                   f"(примерно ${extra * 0.015:.2f}). Продолжить?"):
            return
        self.run_split(todo)

    def run_split(self, indices):
        folder, proj = self.folder, self.proj
        akey, okey, voice = self.akey.get().strip(), self.okey.get().strip(), self.voice_value()
        ids = [proj["scenes"][i]["id"] for i in indices]

        def work():
            for sid in ids:
                i = next((k for k, x in enumerate(proj["scenes"]) if x["id"] == sid), None)
                if i is not None:
                    self.log(f"Делю сцену {i + 1} по фразам...")
                    split_scene(proj, folder, i, akey, okey, voice, self.log)

        def done(_):
            self.cur = min(self.cur or 0, len(proj["scenes"]) - 1)
            self.refresh_list(self.cur)
            self.show_scene()
            self.refresh_costs()
            self.log(f"ГОТОВО: сцен теперь {len(proj['scenes'])}")
        self.bg(work, done)

    def replace_image(self):
        s = self.scene()
        if not s:
            return
        p = filedialog.askopenfilename(
            filetypes=[("Изображения", "*.png *.jpg *.jpeg *.webp")])
        if p:
            Image.open(p).convert("RGB").save(self.folder / "scenes" / f"{s['id']}.png")
            self.drop_ai(s)
            save_project(self.folder, self.proj)
            self.show_scene()
            self.slist.refresh_item(self.cur)
            self.show_preview()

    def regen_voice(self):
        s = self.scene()
        if not s:
            return
        self.apply_fields()
        if not s["narration"]:
            return
        voice, path = s.get("voice") or self.voice_value(), self.folder / "scenes" / f"{s['id']}.mp3"
        okey = self.okey.get().strip()
        self.log("Записываю голос заново...")

        def done(_):
            s["audio_dirty"] = False
            save_project(self.folder, self.proj)
            self.log("ГОТОВО: голос обновлён")
        cast = migrate_cast(self.proj)
        mood = tune_str(s)
        self.bg(lambda: make_scene_voice(s["narration"], voice, cast, path, okey, self.log, mood),
                done)

    def apply_listen(self):
        """Озвучить выбранную сцену с текущими голосом, темпом, тоном и типом и сразу проиграть."""
        s = self.scene()
        if not s:
            return
        self.apply_fields()
        narr = s["narration"].strip()
        if not narr:
            messagebox.showinfo("Монтаж", "В этой сцене нет текста диктора.")
            return
        voice = s.get("voice") or self.voice_value()
        okey = self.okey.get().strip()
        if voice.startswith("openai:") and not okey:
            messagebox.showinfo("Голоса", "Для голосов OpenAI вставьте ключ в окне «Ключи API».")
            self.show_settings()
            return
        path = self.folder / "scenes" / f"{s['id']}.mp3"
        cast, tune, folder = migrate_cast(self.proj), tune_str(s), self.folder
        if not hasattr(self, "_vaudio"):
            self._vaudio = AudioOut()
        self._vaudio.stop()

        def work():
            make_scene_voice(narr, voice, cast, path, okey, self.log, tune)
            wav = OUT_ROOT / "voice_samples" / "scene_preview.wav"
            wav.parent.mkdir(parents=True, exist_ok=True)
            run(["ffmpeg", "-y", "-i", path, "-ar", "22050", "-ac", "1", "-c:a", "pcm_s16le", wav])
            return wav

        def done(wav):
            s["audio_dirty"] = False
            save_project(folder, self.proj)
            self._vaudio.play(wav, 0.0, wav.parent)
            self.log("ГОТОВО: сцена озвучена, играет пример. Понравилось? Собирайте видео.")
        self.bg(work, done, self.listen_scene_btn)

    def play_voice(self):
        s = self.scene()
        p = self.folder / "scenes" / f"{s['id']}.mp3" if s else None
        if p and p.exists():
            open_path(p)
        else:
            messagebox.showinfo("Монтаж", "У этой сцены ещё нет озвучки.")

    def pick_music(self):
        p = filedialog.askopenfilename(
            filetypes=[("Аудио", "*.mp3 *.wav *.m4a *.aac *.ogg")])
        if p:
            self.music.set(p)

    def open_folder(self):
        if self.folder:
            open_path(self.folder)

    def on_render(self):
        if not self.proj:
            messagebox.showinfo("Выпуск", "Сначала создайте или откройте проект.")
            return
        self.apply_fields()
        self.save_publish()
        st = self.current_settings()
        folder, proj, voice = self.folder, self.proj, self.voice_value()
        okey = self.okey.get().strip()
        self.bg(lambda: render(folder, proj, voice, st, self.log, okey), self.after_render,
                self.render_btn)

    def after_render(self, f):
        if "yt_description" not in self.proj or not self.proj["yt_description"]:
            self.y_desc.delete("1.0", "end")
            self.y_desc.insert("1.0", youtube_description(self.proj))
        else:
            self.recalc_hint()
        self.refresh_costs()
        self.open_folder()

    def recalc_hint(self):
        self.log("Длины сцен изменились? Нажмите «Пересчитать главы» на вкладке «Выпуск».")


try:
    import premium_pack
    premium_pack.install(globals())
    PREMIUM = True
except ImportError as _e:
    if "premium_pack" not in str(_e) and "premium_data" not in str(_e):
        raise
except Exception:
    import traceback
    traceback.print_exc()
    PREMIUM = False


def main():
    if os.name == "nt":
        try:
            import ctypes
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    try:
        import lang_kk
        lang_kk.install(app_settings().get("ui_lang", "ru"), OUT_ROOT / "kk_cache.json")
    except Exception:
        pass
    App().mainloop()


if __name__ == "__main__":
    main()
