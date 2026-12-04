"""Commentator voice: text-to-speech clients (Google AI Studio / ElevenLabs) + line scheduling for captions."""
import os, json, base64, hashlib, re, time, ssl, math
import urllib.request, urllib.error
import numpy as np

from .audio import SR

PROVIDERS = ['none', 'google', 'elevenlabs']
STYLE = {
    'en': 'Say like an excited sports commentator: ',
    'ru': 'Скажи как азартный спортивный комментатор: ',
    'kk': 'Қызу спорт комментаторы сияқты айт: ',
}


class VoiceError(Exception):
    pass


def _resample(x, sr_in):
    if sr_in == SR or len(x) == 0:
        return x.astype(np.float32)
    n = int(len(x) * SR / sr_in)
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def _clean(x):
    if x is None or len(x) == 0:
        return x
    a = np.abs(x)
    thr = max(1e-4, a.max() * 0.02)
    idx = np.where(a > thr)[0]
    if len(idx):
        x = x[max(0, idx[0] - int(0.03 * SR)): idx[-1] + int(0.08 * SR)]
    rms = float(np.sqrt(np.mean(x ** 2))) + 1e-9
    x = x * (10 ** (-16 / 20)) / rms
    pk = np.abs(x).max()
    if pk > 0.95:
        x = x * 0.95 / pk
    return x.astype(np.float32)


def _post(url, body, headers, timeout):
    data = json.dumps(body).encode('utf-8')
    last = None
    for attempt in range(3):
        req = urllib.request.Request(url, data=data, method='POST', headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            msg = e.read().decode('utf-8', 'ignore')[:300]
            if e.code in (400, 401, 403, 404):
                raise VoiceError('Озвучка: запрос отклонён (%s). Проверьте ключ/модель/голос. / TTS rejected: %s' % (e.code, msg))
            last = '%s %s' % (e.code, msg)
        except Exception as e:
            last = str(e)
        time.sleep(2 * (attempt + 1))
    raise VoiceError('Озвучка недоступна / TTS failed: %s' % last)


def tts(text, lang='en', provider='google', api_key='', voice=None, model=None, cache_dir=None, timeout=60):
    if provider in (None, '', 'none'):
        return None
    if not api_key:
        raise VoiceError('Нет ключа для озвучки / no TTS API key')
    cache_dir = cache_dir or os.path.join(os.path.expanduser('~'), '.nbs_games3d', 'tts_cache')
    os.makedirs(cache_dir, exist_ok=True)
    h = hashlib.sha1(('%s|%s|%s|%s|%s' % (provider, model, voice, lang, text)).encode('utf-8')).hexdigest()
    cp = os.path.join(cache_dir, h + '.npy')
    if os.path.exists(cp):
        return np.load(cp)
    if provider == 'google':
        model = model or 'gemini-2.5-flash-preview-tts'
        voice = voice or 'Puck'
        url = 'https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s' % (model, api_key)
        body = {'contents': [{'parts': [{'text': STYLE.get(lang, STYLE['en']) + text}]}],
                'generationConfig': {'responseModalities': ['AUDIO'],
                                     'speechConfig': {'voiceConfig': {'prebuiltVoiceConfig': {'voiceName': voice}}}}}
        raw = _post(url, body, {'Content-Type': 'application/json'}, timeout)
        try:
            res = json.loads(raw.decode('utf-8'))
            part = res['candidates'][0]['content']['parts'][0]['inlineData']
        except Exception:
            raise VoiceError('Озвучка: неожиданный ответ Google / unexpected response: %s' % raw[:200])
        rate = 24000
        m = re.search(r'rate=(\d+)', part.get('mimeType', ''))
        if m:
            rate = int(m.group(1))
        pcm = np.frombuffer(base64.b64decode(part['data']), '<i2').astype(np.float32) / 32768
        x = _resample(pcm, rate)
    elif provider == 'elevenlabs':
        vid = voice or 'pNInz6obpgDQGcFmaJgB'
        url = 'https://api.elevenlabs.io/v1/text-to-speech/%s?output_format=mp3_44100_128' % vid
        body = {'text': text, 'model_id': model or 'eleven_multilingual_v2',
                'voice_settings': {'stability': 0.35, 'similarity_boost': 0.8, 'style': 0.6}}
        mp3 = _post(url, body, {'xi-api-key': api_key, 'Content-Type': 'application/json'}, timeout)
        from .ff import ffmpeg_path, run
        p = run([ffmpeg_path(), '-v', 'error', '-i', 'pipe:0', '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], input_bytes=mp3)
        x = np.frombuffer(p.stdout, np.float32).copy()
    else:
        raise VoiceError('unknown provider %s' % provider)
    x = _clean(x)
    np.save(cp, x)
    return x


def _est(text):
    return max(0.9, len(text.split()) / 2.6 + 0.25)


def schedule(lines, synth, min_gap=0.15, max_delay=2.5, duration=None):
    """lines: [(t, text, priority)] -> [{'start','end','text','audio'}] without overlaps.
    Placement is priority-first: important lines (3) keep their moments, less important ones (2, 1) only fill the gaps
    (they may wait at most 1.5 s / 0.8 s), so a filler line can never push a key moment late.
    Only placed lines are sent to the TTS provider."""
    items = [(float(t), str(s), int(p)) for t, s, p in lines if s]
    items.sort(key=lambda x: (-x[2], x[0]))
    wait = {3: max_delay}
    placed = []                       # [start, end, t, text, prio]

    def fits(a, b):
        return all(b + min_gap <= q[0] or a >= q[1] + min_gap for q in placed)
    for t, text, pr in items:
        dur = _est(text)
        lim = wait.get(pr, 1.5 if pr == 2 else 0.8)
        start = max(0.0, t)
        while start - t <= lim:
            if fits(start, start + dur):
                break
            # jump to the end of the first conflicting line
            nxt = [q[1] + min_gap for q in placed if not (start + dur + min_gap <= q[0] or start >= q[1] + min_gap)]
            start = max(nxt) if nxt else start + 0.1
        else:
            continue
        if duration is not None and start >= duration - 0.3:
            continue
        placed.append([start, start + dur, t, text, pr])
    placed.sort(key=lambda q: q[0])
    out = []
    cur = -1.0
    for start, end_est, t, text, pr in placed:
        start = max(start, cur + min_gap) if out else start
        lim = wait.get(pr, 1.5 if pr == 2 else 0.8)
        if start - t > lim + 0.6:          # real voice turned out longer than estimated -> drop this one
            continue
        audio = synth(text)
        if audio is not None and len(audio):
            dur = len(audio) / SR
        else:
            audio = None
            dur = _est(text)
        if duration is not None and start >= duration - 0.3:
            continue
        end = start + dur if duration is None else min(start + dur, duration)
        out.append({'start': start, 'end': end, 'text': text, 'audio': audio, 'priority': pr})
        cur = end
    return out
