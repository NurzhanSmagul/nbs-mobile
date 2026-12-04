# -*- coding: utf-8 -*-
"""3D Игры (NBS GAMES 3D внутри программы): задание выполняется в отдельном процессе, чтобы окно не зависало.
python run_job.py job.json  — job: {"kind": "video"|"preview"|"list", ...}
В stdout строки: LOG <текст> | PROG <0..1> | DONE <json> | ERR <текст>. Стоп — появление файла job["stop_file"]."""
import json
import multiprocessing
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def out(tag, text):
    try:
        sys.stdout.write("%s %s\n" % (tag, str(text).replace("\n", " ")))
        sys.stdout.flush()
    except Exception:
        pass


def game_list():
    from games import available
    from nbs3d import video
    res = []
    for gid in available():
        try:
            c = video.game_class(gid)
            res.append({"id": gid, "name_ru": getattr(c, "NAME_RU", gid), "name": getattr(c, "NAME", gid), "desc_ru": getattr(c, "DESC_RU", ""),
                        "formats": [[k, v.get("name_ru", k), v.get("config", {})] for k, v in getattr(c, "FORMATS", {}).items()],
                        "duration": getattr(c, "DEFAULTS", {}).get("duration", 45)})
        except Exception as e:
            out("LOG", "игра %s не загрузилась: %s" % (gid, e))
    return res


def main():
    job = json.load(open(sys.argv[1], encoding="utf-8"))
    kind = job.get("kind")
    stop_file = job.get("stop_file") or ""
    stop = (lambda: bool(stop_file) and os.path.exists(stop_file))
    log = lambda m: out("LOG", m)
    if kind == "list":
        out("DONE", json.dumps(game_list(), ensure_ascii=False))
        return
    from nbs3d import video
    gid, cfg = job["game"], job["cfg"]
    if kind == "preview":
        g = video.create(gid, cfg)
        sim = g.simulate()
        dur = sim["duration"]
        times = [0.6, dur * 0.2, dur * 0.4, dur * 0.6, dur * 0.8, dur - 1.0]
        paths, _ = video.stills(gid, cfg, times, job["out_dir"], scale=job.get("scale", 0.34), sim=sim, log=log)
        out("DONE", json.dumps({"paths": paths, "duration": dur}, ensure_ascii=False))
        return
    if kind == "video":
        res = video.render_video(gid, cfg, job["out"], W=job.get("W", 1080), H=job.get("H", 1920), ssaa=job.get("ssaa", 2),
                                 workers=job.get("workers") or None, voice_cfg=job.get("voice") or {"provider": "none"},
                                 music_path=job.get("music") or None, log=log, progress=lambda k: out("PROG", "%.4f" % k), stop=stop)
        if res is None:
            out("DONE", json.dumps({"stopped": True}))
        else:
            res["problems"] = [list(p) for p in res.get("problems") or []]
            out("DONE", json.dumps(res, ensure_ascii=False))
        return
    out("ERR", "неизвестное задание %s" % kind)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if sys.platform == "win32":          # процессы рендера — без чёрных окон консоли
        _pw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if os.path.exists(_pw):
            try:
                multiprocessing.set_executable(_pw)
            except Exception:
                pass
    try:
        main()
    except Exception as e:
        out("LOG", traceback.format_exc()[-1500:])
        out("ERR", str(e)[:600])
        sys.exit(1)
