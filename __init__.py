"""Mini-games. Each module games/<id>.py defines one Game subclass with ID == <id>.
GAME_IDS lists the games shown in the app (in order)."""
GAME_IDS = ['marble_cup', 'obby_run', 'smash_tower', 'crash_lab', 'last_base', 'city_chase', 'whos_fake', 'wobble_race', 'army_clash',
            'block_land', 'run_back']


def available():
    """Ids of the games that are present (works from sources and inside the PyInstaller build)."""
    import importlib, importlib.util, pkgutil, os
    found = []
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        found = [m.name for m in pkgutil.iter_modules([here]) if not m.name.startswith('_') and m.name != 'example_drop']
    except Exception:
        found = []
    ids = []
    for g in GAME_IDS:
        if g in found:
            ids.append(g)
            continue
        try:                                   # frozen exe: modules live inside the archive
            if importlib.util.find_spec('games.' + g) is not None:
                ids.append(g)
        except Exception:
            pass
    return ids + sorted(g for g in found if g not in GAME_IDS)
