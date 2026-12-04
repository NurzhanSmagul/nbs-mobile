"""Turns a Game into a finished MP4: simulate -> commentary/TTS -> parallel frame rendering with HUD/captions ->
audio mix -> mux -> automatic technical check.  Also: still previews + contact sheets for visual QA."""
import os, sys, time, math, pickle, tempfile, subprocess, multiprocessing, traceback, importlib
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
from PIL import Image

from .ff import ffmpeg_path, ffprobe_path, run, NOWIN

FPS = 30


# ---------------------------------------------------------------------- game registry
def game_class(game_id):
    mod = importlib.import_module('games.' + game_id)
    for v in vars(mod).values():
        if isinstance(v, type) and getattr(v, 'ID', None) == game_id:
            return v
    raise ValueError('game %s has no class with ID=%r' % (game_id, game_id))


def create(game_id, config):
    return game_class(game_id)(config)


# ---------------------------------------------------------------------- overlay (captions, title, CTA)
def _overlay(game, pil, t, captions, duration, opts):
    from . import hud
    W = pil.width
    try:
        game.hud(pil, t)
    except Exception:
        if opts.get('strict'):
            raise
        traceback.print_exc()
    # opening hook
    tt = game.title_text() if hasattr(game, 'title_text') else None
    if tt and t < 2.6:
        k = min(1.0, t / 0.35) if t < 2.2 else max(0.0, 1 - (t - 2.2) / 0.4)
        top, bottom = (tt if isinstance(tt, (list, tuple)) else (tt, None))
        if top:
            hud.title_card(pil, top, bottom, k=k)
    # commentator captions
    if captions and opts.get('captions', True):
        hl = None
        if hasattr(game, 'caption_highlights'):
            try:
                hl = game.caption_highlights()
            except Exception:
                hl = None
        for c in captions:
            if c['start'] <= t < c['end'] + 0.15:
                chunks = caption_chunks(c['text'])
                span = max(0.3, c['end'] - c['start'])
                # long lines are shown in balanced chunks synced to the voice; short ones whole
                ci = min(len(chunks) - 1, int((t - c['start']) / span * len(chunks)))
                hud.caption(pil, chunks[ci], y=int(pil.height * opts.get('caption_y', 0.70)), size=84, highlight_words=hl)
                break
    cta = game.cta_text() if hasattr(game, 'cta_text') else None
    if cta and t > duration - 4.0:
        hud.cta(pil, cta, k=min(1.0, (t - (duration - 4.0)) / 0.4))


def caption_chunks(text, max_words=7):
    words = text.split()
    if len(words) <= max_words:
        return [text]
    n = int(math.ceil(len(words) / 6.0))
    size = int(math.ceil(len(words) / float(n)))
    return [' '.join(words[i:i + size]) for i in range(0, len(words), size)]


# ---------------------------------------------------------------------- workers
_W = {}


def _worker_init(job_path):
    with open(job_path, 'rb') as f:
        job = pickle.load(f)
    sys.path.insert(0, job['root'])
    from .render import Renderer
    g = create(job['game_id'], job['cfg'])
    g.sim = job['sim']
    g.setup()
    _W['job'] = job
    _W['game'] = g
    _W['R'] = Renderer(job['W'], job['H'], job['ssaa'])


def render_frame(game, R, t, job):
    scene, cam = game.frame(t)
    img = R.render(scene, cam)
    pil = Image.fromarray(img)
    _overlay(game, pil, t, job.get('captions'), job['duration'], job.get('opts', {}))
    return np.asarray(pil.convert('RGB'))


def _render_chunk(args):
    job_path, f0, f1, out = args
    if 'job' not in _W or _W.get('job_path') != job_path:
        _worker_init(job_path)
        _W['job_path'] = job_path
    job, g, R = _W['job'], _W['game'], _W['R']
    tmp = out[:-4] + '.tmp.mp4'
    p = subprocess.Popen([ffmpeg_path(), '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % (job['W'], job['H']),
                          '-r', str(FPS), '-i', '-', '-c:v', 'libx264', '-preset', job.get('preset', 'veryfast'), '-crf', str(job.get('crf', 18)),
                          '-pix_fmt', 'yuv420p', tmp], stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
    for f in range(f0, f1):
        fr = render_frame(g, R, f / FPS, job)
        p.stdin.write(np.ascontiguousarray(fr).tobytes())
    p.stdin.close()
    err = p.stderr.read()
    if p.wait() != 0:
        raise RuntimeError('ffmpeg: ' + err.decode('utf-8', 'ignore')[-400:])
    os.replace(tmp, out)
    return f0, f1, out


# ---------------------------------------------------------------------- commentary
def build_commentary(lines, duration, voice_cfg, log=print):
    """voice_cfg: {'provider': 'none'|'google'|'elevenlabs', 'api_key', 'voice', 'model', 'lang'}"""
    from . import voice
    prov = (voice_cfg or {}).get('provider', 'none')

    def synth(text):
        if prov == 'none':
            return None
        try:
            return voice.tts(text, lang=voice_cfg.get('lang', 'en'), provider=prov, api_key=voice_cfg.get('api_key', ''),
                             voice=voice_cfg.get('voice'), model=voice_cfg.get('model'))
        except Exception as e:
            log('TTS error: %s' % e)
            return None
    sched = voice.schedule(sorted(lines, key=lambda x: x[0]), synth, duration=duration)
    return sched


# ---------------------------------------------------------------------- main entry
def render_video(game_id, config, out_path, W=1080, H=1920, ssaa=2, workers=None, voice_cfg=None, music_path=None,
                 music_gain_db=-15.0, log=print, progress=None, preset='veryfast', opts=None, stop=lambda: False):
    """Render a full Short. Returns dict(path, duration, seconds, problems)."""
    t0 = time.time()
    opts = dict(opts or {})
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    g = create(game_id, config)
    log('Симуляция игры…')
    sim = g.simulate()
    g.sim = sim
    duration = float(sim['duration'])
    n_frames = int(round(duration * FPS))
    lang = g.cfg.get('lang', 'en')
    vc = dict(voice_cfg or {'provider': 'none'})
    vc.setdefault('lang', lang)
    log('Комментарии: %d реплик' % len(sim.get('lines', [])))
    sched = build_commentary(sim.get('lines', []), duration, vc, log)
    captions = [{'start': c['start'], 'end': c['end'], 'text': c['text']} for c in sched]
    work = tempfile.mkdtemp(prefix='nbs3d_')
    job = {'game_id': game_id, 'cfg': g.cfg, 'sim': sim, 'W': W, 'H': H, 'ssaa': ssaa, 'duration': duration,
           'captions': captions, 'root': root, 'preset': preset, 'opts': opts}
    job_path = os.path.join(work, 'job.pkl')
    with open(job_path, 'wb') as f:
        pickle.dump(job, f, protocol=4)
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    chunk = 45
    ranges = [(a, min(n_frames, a + chunk)) for a in range(0, n_frames, chunk)]
    log('Рендер %d кадров (%d процессов)…' % (n_frames, workers))
    files = {}
    done = 0
    if workers == 1:
        for a, b in ranges:
            if stop():
                return None
            _, _, out = _render_chunk((job_path, a, b, os.path.join(work, 'c_%05d.mp4' % a)))
            files[a] = out
            done += b - a
            if progress:
                progress(done / n_frames)
    else:
        ctx = multiprocessing.get_context('spawn')
        with ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as ex:
            futs = [ex.submit(_render_chunk, (job_path, a, b, os.path.join(work, 'c_%05d.mp4' % a))) for a, b in ranges]
            for fu in as_completed(futs):
                a, b, out = fu.result()
                files[a] = out
                done += b - a
                if progress:
                    progress(done / n_frames)
                if stop():
                    ex.shutdown(cancel_futures=True)
                    return None
    lst = os.path.join(work, 'list.txt')
    with open(lst, 'w', encoding='utf-8') as f:
        for a, _ in ranges:
            f.write("file '%s'\n" % files[a].replace('\\', '/'))
    vid = os.path.join(work, 'video.mp4')
    run([ffmpeg_path(), '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', vid])
    log('Звук: эффекты, музыка, голос…')
    from . import audio
    voice_clips = [(c['start'], c['audio']) for c in sched if c.get('audio') is not None]
    style = None if music_path else g.music()
    audio_problem = None
    try:
        mix = audio.mix(duration, sim.get('events', []), music_style=style, music_gain_db=music_gain_db, voice=voice_clips,
                        seed=g.cfg.get('seed', 1), music_intensity=g.music_intensity())
    except Exception as e:            # never lose a finished picture because of the sound - retry simpler, report it
        log('⚠ ошибка звука: %s' % e)
        traceback.print_exc()
        audio_problem = ('audio', 0.0)
        try:
            mix = audio.mix(duration, sim.get('events', []), music_style=None, voice=voice_clips, seed=g.cfg.get('seed', 1))
        except Exception:
            mix = np.zeros((int(round(duration * audio.SR)), 2), np.float32)
    if music_path:
        try:
            m = audio.load_audio(music_path)
            n = len(mix)
            reps = int(math.ceil(n / max(1, len(m))))
            m = np.tile(m, (reps, 1))[:n] * (10 ** (music_gain_db / 20))
            fade = np.ones(n, np.float32)
            fl = min(n, int(1.5 * audio.SR))
            fade[-fl:] = np.linspace(1, 0, fl)
            mix = np.clip(mix + m * fade[:, None], -1, 1).astype(np.float32)
        except Exception as e:
            log('music file error: %s' % e)
    wav = os.path.join(work, 'mix.wav')
    audio.write_wav(wav, mix)
    tmp_out = out_path[:-4] + '.tmp.mp4'
    run([ffmpeg_path(), '-y', '-v', 'error', '-i', vid, '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'copy',
         '-af', 'loudnorm=I=-14:TP=-1.5:LRA=9,alimiter=limit=0.8:level=false', '-c:a', 'aac', '-b:a', '192k', '-ar', '44100', '-shortest', tmp_out])
    os.replace(tmp_out, out_path)
    probs = tech_check(out_path, duration)
    if audio_problem:
        probs.append(audio_problem)
    for k, v in probs:
        log('⚠ автопроверка: %s @ %.2f' % (k, v))
    secs = time.time() - t0
    log('Готово за %.0f с: %s' % (secs, out_path))
    try:
        import shutil
        shutil.rmtree(work, ignore_errors=True)
    except Exception:
        pass
    return {'path': out_path, 'duration': duration, 'seconds': secs, 'problems': probs}


def tech_check(path, expect_dur=None):
    import re
    probs = []
    p = run([ffmpeg_path(), '-i', path, '-vf', 'blackdetect=d=0.1:pix_th=0.05,freezedetect=n=0.0008:d=1.5', '-an', '-f', 'null', '-'], check=False)
    txt = p.stderr.decode('utf-8', 'ignore')
    for m in re.findall(r'black_start:([0-9.]+)', txt):
        probs.append(('black', float(m)))
    for m in re.findall(r'freeze_start: ([0-9.]+)', txt):
        probs.append(('freeze', float(m)))
    if expect_dur:
        q = run([ffprobe_path(), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path], check=False)
        try:
            d = float(q.stdout.decode().strip())
            if abs(d - expect_dur) > 0.3:
                probs.append(('duration', d))
        except Exception:
            pass
    return probs


# ---------------------------------------------------------------------- QA helpers
def stills(game_id, config, times, out_dir, scale=0.5, ssaa=1, sim=None, with_overlay=True, log=print):
    """Render still frames (for checking before export). Returns list of file paths."""
    from .render import Renderer
    os.makedirs(out_dir, exist_ok=True)
    g = create(game_id, config)
    if sim is None:
        sim = g.simulate()
    g.sim = sim
    g.setup()
    W, H = int(1080 * scale), int(1920 * scale)
    R = Renderer(W, H, ssaa)
    sched = build_commentary(sim.get('lines', []), sim['duration'], {'provider': 'none'}, log) if with_overlay else []
    job = {'duration': sim['duration'], 'captions': [{'start': c['start'], 'end': c['end'], 'text': c['text']} for c in sched], 'opts': {}}
    paths = []
    for t in times:
        t = min(float(t), sim['duration'] - 1e-3)
        if with_overlay:
            fr = render_frame(g, R, t, job)
        else:
            scene, cam = g.frame(t)
            fr = R.render(scene, cam)
        p = os.path.join(out_dir, '%s_%06.2f.jpg' % (game_id, t))
        Image.fromarray(fr).save(p, quality=88)
        paths.append(p)
    return paths, sim


def contact_sheet(paths, out_path, cols=4, width=270):
    ims = [Image.open(p) for p in paths]
    if not ims:
        return None
    h = int(ims[0].height * width / ims[0].width)
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * width, rows * h), (0, 0, 0))
    from PIL import ImageDraw
    d = ImageDraw.Draw(sheet)
    for i, (im, p) in enumerate(zip(ims, paths)):
        x, y = (i % cols) * width, (i // cols) * h
        sheet.paste(im.resize((width, h)), (x, y))
        d.text((x + 6, y + 4), os.path.basename(p).rsplit('_', 1)[-1][:-4] + 's', fill=(255, 255, 0))
    sheet.save(out_path, quality=88)
    return out_path
