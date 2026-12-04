# Downloads FFmpeg (64-bit, Gyan essentials: works on Windows 7/8/10/11) into ffmpeg_bin using Python's own SSL (works on Windows 7/8 without TLS 1.2 tweaks)
import os, sys, zipfile, tempfile, urllib.request, shutil
here = os.path.dirname(os.path.abspath(__file__))
url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
bin_dir = os.path.join(here, "ffmpeg_bin")
tmp = os.path.join(tempfile.gettempdir(), "ffmpeg_nbs.zip")
print("Downloading FFmpeg (about 100 MB) ...")
urllib.request.urlretrieve(url, tmp)
os.makedirs(bin_dir, exist_ok=True)
got = set()
with zipfile.ZipFile(tmp) as z:
    for n in z.namelist():
        b = os.path.basename(n).lower()
        if b in ("ffmpeg.exe", "ffprobe.exe"):
            with z.open(n) as src, open(os.path.join(bin_dir, b), "wb") as dst:
                shutil.copyfileobj(src, dst)
            got.add(b)
if got != {"ffmpeg.exe", "ffprobe.exe"}:
    sys.exit("ffmpeg not found in archive")
print("FFmpeg ready.")
