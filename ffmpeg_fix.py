# -*- coding: utf-8 -*-
"""FFmpeg: найти, добавить в PATH, при необходимости скачать самому (Windows).
Без FFmpeg сборка видео падает с «[WinError 2] Не удается найти указанный файл»."""
import os, sys, shutil, zipfile, tempfile, threading, urllib.request
from pathlib import Path

# Сборка Gyan «essentials» работает и на Windows 7/8 (64-бит); сборки BtbN требуют Windows 10.
URLS = [
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
    "https://github.com/GyanD/codexffmpeg/releases/download/7.1/ffmpeg-7.1-essentials_build.zip",
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
]
# коды Windows «программа не может запуститься» (нет функции/DLL в этой версии Windows)
CRASH_CODES = {3221225785, 3221225781, 3221225595, 3221225477, 3221225506, -1073741511, -1073741515, -1073741701, -1073741819, -1073741790}


def old_windows():
    try:
        return sys.platform == "win32" and sys.getwindowsversion().major < 10
    except Exception:
        return False
_lock = threading.Lock()
_HOME = None


def _dirs(home=None):
    here = Path(__file__).resolve().parent
    out = [here / "ffmpeg_bin", Path(getattr(sys, "_MEIPASS", here)) / "ffmpeg_bin", Path(sys.executable).parent / "ffmpeg_bin",
           here / "nbs_engine" / "ffmpeg_bin"]
    if home:
        out.insert(0, Path(home) / "ffmpeg_bin")
    return out


def ensure_path(home=None):
    """Добавляет в PATH все папки, где лежит ffmpeg (в том числе вложенную bin после распаковки)."""
    global _HOME
    if home:
        _HOME = Path(home)
    exe = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    for d in _dirs(_HOME):
        try:
            if not d.exists():
                continue
            found = [d] if (d / exe).exists() else [f.parent for f in d.rglob(exe)][:1]
            for x in found:
                if str(x) not in os.environ.get("PATH", ""):
                    os.environ["PATH"] = str(x) + os.pathsep + os.environ.get("PATH", "")
        except Exception:
            pass
    if sys.platform == "darwin":
        for x in ("/opt/homebrew/bin", "/usr/local/bin"):
            if x not in os.environ.get("PATH", ""):
                os.environ["PATH"] = x + os.pathsep + os.environ.get("PATH", "")


def have():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def works(timeout=25):
    """True — FFmpeg запускается; False — падает (сборка не подходит к Windows); None — неизвестно
    (долго запускается, например его проверяет антивирус). Вызывать только НЕ из окна (в фоне)."""
    import subprocess
    try:
        for exe in ("ffmpeg", "ffprobe"):
            r = subprocess.run([exe, "-version"], capture_output=True, timeout=timeout,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode != 0:
                return False
        return True
    except subprocess.TimeoutExpired:
        return None
    except Exception:
        return False


def repair(home=None, log=print):
    """FFmpeg есть, но не запускается: убираем его из нашей папки и качаем совместимую сборку."""
    target = Path(home or _HOME or Path.home()) / "ffmpeg_bin"
    log("FFmpeg не запускается на этой Windows: скачиваю совместимую версию (Windows 7/8/10/11)…")
    for b in ("ffmpeg.exe", "ffprobe.exe"):
        try:
            for f in list(target.rglob(b)) if target.exists() else []:
                f.unlink()
        except Exception:
            pass
    return download(home, log, force=True)


def download(home=None, log=print, force=False):
    """Скачивает ffmpeg.exe и ffprobe.exe в <папка данных>/ffmpeg_bin. Возвращает True, если FFmpeg теперь есть и запускается."""
    with _lock:
        ensure_path(home)
        if have() and works() is not False and not force:
            return True
        if sys.platform != "win32":
            log("FFmpeg не найден. Установите его: Mac — brew install ffmpeg, Linux — sudo apt install ffmpeg")
            return False
        target = Path(home or _HOME or Path.home()) / "ffmpeg_bin"
        target.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.gettempdir()) / "ffmpeg_dl.zip"
        urls = [u for u in URLS if not (old_windows() and "BtbN" in u)]
        for url in urls:
            try:
                log("Скачиваю FFmpeg (~100 МБ, один раз): %s" % url)
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
                    total = int(r.headers.get("Content-Length") or 0)
                    got, step = 0, 0
                    while True:
                        b = r.read(1 << 20)
                        if not b:
                            break
                        f.write(b)
                        got += len(b)
                        if total and got * 10 // total > step:
                            step = got * 10 // total
                            log("  FFmpeg: %d%%" % (step * 10))
                names = set()
                with zipfile.ZipFile(tmp) as z:
                    for n in z.namelist():
                        b = os.path.basename(n).lower()
                        if b in ("ffmpeg.exe", "ffprobe.exe"):
                            with z.open(n) as src, open(target / b, "wb") as dst:
                                shutil.copyfileobj(src, dst)
                            names.add(b)
                if names == {"ffmpeg.exe", "ffprobe.exe"}:
                    os.environ["PATH"] = str(target) + os.pathsep + os.environ.get("PATH", "")
                    ensure_path(home)
                    if works() is not False:
                        log("FFmpeg готов: %s" % target)
                        return True
                    log("  эта сборка не запускается на этой Windows, пробую следующую")
                    continue
                log("  в архиве нет ffmpeg.exe, пробую следующее зеркало")
            except Exception as ex:
                log("  не получилось: %s" % ex)
        log("[!] FFmpeg скачать не удалось. Скачайте вручную https://www.gyan.dev/ffmpeg/builds/ и положите ffmpeg.exe и ffprobe.exe в папку %s" % target)
        return False


def is_missing_error(err):
    s = str(err)
    return isinstance(err, FileNotFoundError) or "WinError 2" in s or "No such file or directory: 'ff" in s
