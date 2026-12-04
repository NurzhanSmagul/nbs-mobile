"""ffmpeg helpers (works in dev mode and inside a PyInstaller build)."""
import os, sys, shutil, subprocess

NOWIN = 0x08000000 if os.name == 'nt' else 0


def app_root():
    base = getattr(sys, '_MEIPASS', None)
    if base:
        return base
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def asset(*parts):
    return os.path.join(app_root(), 'assets', *parts)


def _find(name):
    exe = name + ('.exe' if os.name == 'nt' else '')
    cands = [os.path.join(app_root(), 'bin', exe),
             os.path.join(os.path.dirname(os.path.abspath(sys.argv[0] or '.')), 'bin', exe),
             os.path.join(os.path.dirname(os.path.abspath(sys.argv[0] or '.')), exe)]
    for c in cands:
        if os.path.isfile(c):
            return c
    w = shutil.which(name)
    if w:
        return w
    raise RuntimeError('ffmpeg not found: put %s into the "bin" folder next to the program (run setup_ffmpeg.bat).' % exe)


def ffmpeg_path():
    return _find('ffmpeg')


def ffprobe_path():
    return _find('ffprobe')


def run(args, input_bytes=None, check=True):
    p = subprocess.run(args, input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
    if check and p.returncode != 0:
        raise RuntimeError('ffmpeg error: ' + p.stderr.decode('utf-8', 'ignore')[-800:])
    return p
