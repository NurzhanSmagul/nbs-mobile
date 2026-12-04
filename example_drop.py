"""EXAMPLE GAME (reference for the team): balls with flags drop through a peg board into scoring bins.
Shows the full contract: config/formats, deterministic simulation with recording, sound events,
commentary lines, setup() building static meshes once, frame() building the scene, hud() overlay."""
import math
import numpy as np

from nbs3d import *
from nbs3d.game import Game, sfx, interp_frames
from nbs3d.physics import SphereWorld


class ExampleDrop(Game):
    ID = 'example_drop'
    NAME = 'Peg Drop (example)'
    NAME_RU = 'Шарики в лунки (пример)'
    DESC_RU = 'Шары стран падают через штырьки - кто наберёт больше очков.'
    MUSIC = 'arcade'
    FORMATS = {
        'countries': {'name_ru': 'Страны', 'name_en': 'Countries', 'config': {'participant_mode': 'countries', 'count': 8}},
        'names': {'name_ru': 'Имена из комментариев', 'name_en': 'Comment names', 'config': {'participant_mode': 'names', 'count': 8}},
    }
    DEFAULTS = {'duration': 16.0}

    # ------------------------------------------------------------------ simulation (runs once)
    def simulate(self):
        cfg = self.cfg
        rng = self.rng
        P = self.participants()
        dur = float(cfg['duration'])
        w = SphereWorld(restitution=0.45)
        board = self._board_mesh()
        w.add_static_mesh(board)
        # invisible colliders: front glass + side walls so no ball can escape the board
        w.add_static_mesh(merge([box(9, 12, 0.2).moved(0, 6, 1.1), box(0.2, 12, 2.4).moved(-4.6, 6, 0), box(0.2, 12, 2.4).moved(4.6, 6, 0)]))
        for i, p in enumerate(P):
            w.add_ball((rng.uniform(-2.5, 2.5), 9.5 + i * 0.7, 0.0), r=0.32)
        pos, rot = w.run(dur)
        # sound + commentary from physics events
        events, lines = [], []
        last = -1
        for (t, kind, s, p, i) in w.events:
            if t - last > 0.04:                       # avoid hundreds of clicks in the same instant
                events.append(sfx(t, 'click', gain_db=-10 + 8 * s, pan=float(np.clip(p[0] / 4, -1, 1)), pitch=0.9 + s * 0.3, strength=s))
                last = t
        final_x = pos[-1, :, 0]
        bins = np.clip(((final_x + 4.0) / 8.0 * 5).astype(int), 0, 4)
        scores = [10, 50, 100, 50, 10]
        pts = [scores[b] for b in bins]
        order = list(np.argsort(pts)[::-1])
        lines.append((0.4, self.tr('Who lands in the 100?', 'Кто попадёт в сотню?', 'Кім 100-ге түседі?'), 3))
        lines.append((dur - 3.0, self.tr('%s wins!' % P[order[0]]['name'], 'Побеждает %s!' % P[order[0]]['name'], '%s жеңді!' % P[order[0]]['name']), 3))
        events.append(sfx(dur - 3.0, 'victory', gain_db=-4))
        return {'duration': dur, 'events': events, 'lines': lines, 'pos': pos, 'rot': rot, 'players': P, 'points': pts, 'order': order}

    def _board_mesh(self):
        parts = [box(9, 0.3, 2.0, (90, 80, 120)).moved(0, -0.15, 0)]                   # floor of the bins
        for x in np.linspace(-4.0, 4.0, 6):
            parts.append(box(0.15, 1.2, 2.0, (240, 240, 250)).moved(x, 0.6, 0))         # bin walls
        for r in range(6):
            for c in range(7 - r % 2):
                x = -3.0 + c * 1.0 + (0.5 if r % 2 else 0)
                parts.append(cylinder(0.12, 2.0, 8, (250, 200, 60)).transformed(R=rot_x(math.pi / 2)).moved(x, 2.0 + r * 1.1, 0))
        parts.append(box(9, 12, 0.2, (40, 44, 70)).moved(0, 6, -1.1))                    # back plate
        parts += [box(0.2, 12, 2.4, (70, 74, 110)).moved(s * 4.6, 6, 0) for s in (-1, 1)]  # side walls
        return merge(parts)

    # ------------------------------------------------------------------ per render worker
    def setup(self):
        self.board = self._board_mesh()
        self.balls = []
        for p in self.sim['players']:
            m = icosphere(0.32, 2, p['color'])
            if p.get('flag'):
                try:
                    from nbs3d import assets
                    m = paint_sphere_image(m, assets.flag_rect(p['flag']))
                except Exception:
                    pass
            self.balls.append(m)

    def frame(self, t):
        sim = self.sim
        sc = Scene(sky='studio', ground=Ground(kind='tiles', tile=3, color=(70, 74, 100)), fog=Fog(30, 90))
        sc.add(Obj(self.board, outline=True, shadow=False))
        pos = interp_frames(sim['pos'], t)
        rot = sim['rot'][min(len(sim['rot']) - 1, int(t * 30))]
        for i, m in enumerate(self.balls):
            sc.add(Obj(m, pos=pos[i], rot=rot[i], shadow_plane=((0, 0, -1.0), (0, 0, 1))))
        # camera follows the average height of the balls, slight orbit
        cy = float(np.clip(np.median(pos[:, 1]), 2.5, 9.0))
        cam = Camera(pos=(math.sin(t * 0.2) * 1.5, cy + 1.0, 13.0), target=(0, cy - 0.5, 0), fov=50)
        return sc, cam

    def hud(self, img, t):
        from nbs3d import hud
        sim = self.sim
        if t > sim['duration'] - 3.2:
            o = sim['order'][0]
            p = sim['players'][o]
            hud.winner(img, p['name'], flag=p.get('flag'), color=p['color'], k=min(1, (t - sim['duration'] + 3.2) / 0.5), lang=self.lang())
