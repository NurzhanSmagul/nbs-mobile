# NBS GAMES 3D — engine guide for game developers

Product: a Windows desktop app (sold by NBS SOFT to YouTubers) that renders **viral vertical YouTube Shorts of
auto-played 3D mini-games**. The user picks a game + format + participants (countries / names from comments /
colours), language (en/ru/kk) and presses Render → gets a finished 1080x1920, 30 fps MP4 with HUD, commentator
captions, sound effects and music. Every video must be different (seeded randomness), watchable to the end
(suspense + clear winner) and look polished. YouTube demonetises "template/mass-produced" content, so each run
must vary: different tracks/maps/obstacles/camera moves/events from the seed, a commentator, a story arc.

Project root: `/home/claude/NBSGames3D`. Engine package: `nbs3d`. Games: `games/<id>.py` (one module per game).
Reference implementation of the contract: `games/example_drop.py` (simple, read it first).

## Hard rules
* Runtime deps: **numpy, Pillow, opencv (cv2)** + stdlib. No scipy at runtime. Python **3.8–3.13** compatible:
  no `match`, no `X | Y` annotations, no `str.removeprefix`, no walrus-heavy tricks; numpy 1.21+ and 2.x.
* Deterministic: everything random comes from `self.rng` (nbs3d.math3d.Rng seeded by cfg['seed']) or
  `np.random.default_rng(seed)`. Same config → identical video. Never use the global `random`/`np.random` state.
* **Simulate once, draw many**: all physics/AI runs in `simulate()` at a fixed timestep and is RECORDED per video
  frame (30 fps) into numpy arrays in the returned `sim` dict. `frame(t)` must only *read* the recording
  (use `interp_frames(arr, t)` for smooth slow-motion). Render workers run in separate processes and never simulate.
* Performance budget per frame at 1080x1920 with ssaa=2: **≤ 250 ms** (aim 100–180 ms) on one core.
  Keep visible triangles ≲ 15–20k. Build static meshes ONCE in `setup()` (cache them on self), never per frame.
  Use `lod=1` characters for crowds, `icosphere(r, 1)` for small/far balls.
* Only edit your own game file(s) (`games/<id>.py`, optional helper `games/_<id>_*.py`). If you need an engine
  change, implement it locally in your game module (subclass/helper) and mention it in your report — do not edit
  `nbs3d/*` (other people work there in parallel).

## Coordinates, units
Right-handed, **Y up**, metres. Rotations are 3x3 numpy matrices: `rot_x(a) rot_y(a) rot_z(a) rot_axis(axis,a)`,
`euler(yaw,pitch,roll)`, `look_rot(forward)` (local +Z → forward), `yaw_to(dx,dz)`. Helpers: `normalize, lerp,
clamp, smoothstep, ease_in_out, ease_out_back, damp(cur,target,k,dt)`. `from nbs3d import *` gives everything.

## Rendering model (`nbs3d.scene`, `nbs3d.render`)
```python
sc = Scene(sky='day', ground=Ground(kind='grass', tile=4), fog=Fog(40, 160), light=Light(), outline_px=2.2,
           shadow_strength=0.38, bloom=0.25, vignette=0.32, exposure=1.0)
sc.add(Obj(mesh, pos=(x,y,z), rot=R, scale=1.0, outline=True, shadow=True, shadow_plane=None, double=False,
           tint=None, bias=0.0, emissive=False, unlit=False, verts=None, groups=None, shadow_pts=None))
sc.add_sprite(Sprite(pos, radius=0.5, color=(255,255,255), alpha=0.6, kind='soft'|'disc'|'glow'))
cam = Camera(pos=(0,5,12), target=(0,1,0), fov=55, roll=0.0)
return sc, cam            # from Game.frame(t)
```
* Sky presets: `'day' 'sunset' 'night' 'overcast' 'space' 'studio' 'lava'` or `Sky(top, horizon, below, sun, clouds,
  stars, cloud_color)`. The sun direction is `Light.direction` (default from upper-left-front).
* `Ground(kind=..., tile=metres_per_texture, y=0, scroll=(u,v) metres for animated water/lava/conveyors)` is an
  infinite textured floor (fast, perspective-correct). Kinds: grass sand dirt asphalt road snow water lava checker
  tiles wood metal stone space (+ `color=` to tint). Use `Ground(texture=np_uint8_img)` for your own.
  Objects standing on the floor cast soft shadows onto it automatically (`shadow=True`).
* Other receivers (tracks, platforms, walls): pass `shadow_plane=(point, normal)` on the casting Obj.
* `Fog(start, end, color=None)` fades to the horizon colour — use it to hide the edge of the world and for depth.
* Light: `Light(direction, color, ambient, sky, ground, rim, toon=True, strength)`. Night scenes: lower ambient,
  coloured `sky`; emissive meshes (`mesh.emissive()` or Obj(emissive=True)) stay bright and bloom.
* Outlines: dark toon outline around objects with `outline=True` (computed from an ID buffer). Per-face `groups`
  (0..15) give inner outlines between parts.
* **Painter's algorithm** (no z-buffer): triangles are sorted by their centroid depth. Consequences:
  - Never put two surfaces on top of each other (decal stickers, glass on a body): **tile** them instead (cut the
    region out, see `extrude_regions`) or make small protruding parts and mark them `mesh.decal(-0.03)`
    (negative = drawn later, metres). Eyes/hats/lights in the engine use `decal`.
  - Big triangles next to small objects can sort wrongly → **subdivide** big environment faces
    (`subdivide(mesh, 1..3)`), build tracks/walls from many segments (≈0.5–2 m), avoid huge single quads near
    the camera (the infinite `Ground` is not a mesh and has no such problem).
  - Interpenetrating objects (a ball sunk into a track) can flicker: keep physics contact distances clean.
  - If an object must always be on top (UI-like 3D marker), give the Obj `bias=-0.5`.
* `Renderer(W,H,ssaa).project(cam, pts)` → screen xy, depth, in-front mask (for 2D name tags in hud()).

## Meshes (`nbs3d.mesh`) — all return `Mesh` (CCW faces, per-face colours 0-255)
`box(sx,sy,sz,col,center)`, `box_bottom` (stands on y=0), `icosphere(r,subdiv,col)`, `uv_sphere`, `cylinder(r,h,seg,col,
r_top=None,caps=True,base_y=None)`, `cone(r,h,seg,col,base_y=0)`, `capsule(r,h)`, `lathe(profile[(r,y)],seg)`,
`plane(w,d,col,nx,nz)` (faces +Y), `torus(R,r)`, `wedge(sx,sy,sz)` (ramp), `extrude(poly2d,depth,col)`,
`extrude_regions(outer, [(poly,col)...], depth, col, seg_regions)` (coloured windows/doors without overlap),
`sweep(profile2d, path3d, ups=None, col, closed_profile)` (tracks, rails, tubes, roads), `tube(path, r)`,
`merge([...])`, `subdivide(m,n)`, `weld(m)`, `paint_sphere_image(m, img)` (flag on a ball/body),
`checker_paint(m,c1,c2,size)`, `jitter_colors(m,0.06,seed)` (hand-made low-poly look).
Mesh methods: `.moved(x,y,z) .rotated(yaw,pitch,roll) .scaled(sx,sy,sz) .transformed(R,t,s) .colored(col)
.shaded(f) .emissive() .decal(bias) .paint(fn) .double_sided() .flipped() .copy()`; fields `V F C E B N`.

Ready models (`from nbs3d import props3d`): `tree_round tree_pine rock crate barrel tnt building house fence lamp
traffic_cone coin trophy podium flag_pole(img) mountain cloud arrow_sign cannon slingshot ring_gate`.

## Characters (`nbs3d.character`)
```python
ch = Character(style='stick'|'bean'|'blocky', color=(r,g,b), skin=WHITE, limb=BLACK, height=1.8, lod=0|1,
               hat=None|'cap'|'party'|'crown'|'helmet'|'horns'|'hard_hat'|'tophat' or (kind,(r,g,b)),
               item=None|'sword'|'axe'|'spear'|'shield'|'bow'|'hammer'|'flag'|'torch', item_color=None,
               pattern_img=None (e.g. assets.flag_rect(code) painted on the body), cape=None, shoes=, belt=)
obj = ch.obj(pos, yaw, pose=anim('run', t), expression='happy', scale=1.0, tint=None)   # -> Obj (add to scene)
```
'stick' = NBS brand style (big round white head with a cartoon face, thin dark limbs). 'bean' = jelly-bean party
character. 'blocky' = cube characters for voxel games — **never** copy Minecraft/Roblox look (no Steve colours,
no Roblox noob yellow/blue): use white/colourful bodies and our cartoon faces.
Character faces +Z, its left = +X. Expressions: happy, happy_closed, laugh, cheer, neutral, shock, scared, scream,
angry, determined, sad, dead. Animations `anim(name, t, speed=1)`: idle run walk jump(k 0..1) fall cheer wave point
punch attack(sword/axe swing) shoot throw(k) die(k) hit(k) dance push sit scared tpose; `blend_pose(a,b,k)`.
Poses are dicts joint → (pitch,yaw,roll): root, spine, head, arm_l/r, fore_l/r, leg_l/r, shin_l/r, plus 'y'.
`ch.hand_pos('r', pos, yaw, pose)` world hand position; `ch.head_top(pos)`.

## Vehicles (`nbs3d.vehicles`)
`car = Car(kind='sedan'|'sports'|'suv'|'truck'|'bus'|'van'|'kart', color, police=False, taxi=False)`;
`car.objs(pos, R, wheel_spin, steer, t)` → list of Obj (police lights flash with t);
`car.dent(point_world, push_dir_world, radius, depth, pos=, R=)` crumples the body (call it in setup()/frame() by
replaying the recorded impacts — dents are visual state, re-apply them deterministically: e.g. keep a list of
(t, point_local, dir_local, radius, depth) in sim and apply all impacts with t <= current t on a fresh car, cache
by impact count); `car.detach('door_l'|'door_r'|'bumpers'|'wheel_fl'...)` → (mesh, local_centre) for debris;
`car.reset()`; fields L, W, Hh, wr (wheel radius), wheel_pos, damage, smoke.

## Physics (`nbs3d.physics`) — use inside simulate()
* `SphereWorld(restitution, friction, rolling_drag, air_drag, ball_restitution)`: `add_static_mesh(mesh,pos,R)`,
  `add_kinematic_mesh(mesh_local, pose_fn(t)->(R,p))` (spinning bars, moving platforms), `add_boost(lo,hi,accel)`,
  `add_ball(p, r, v)`, `step(dt)`, `run(duration, dt=1/240, record_fps=30, on_step=fn)` → (pos[f,n,3], rot[f,n,3,3]),
  `events` = (t, 'hit'|'ball', strength, pos, ball_index) → make click/bounce sounds from them (throttle!).
  Also has `active` mask (set False to freeze/eliminate a ball) and `pos/vel` arrays you may edit in on_step.
* `BoxWorld(ground_y, restitution, friction)`: `add_box(p, size, v, R, w, mass, asleep)`, `add_wall(lo,hi)`,
  `impulse(i, J, at)`, `explode(center, strength, radius)`, `run(duration)` → (pos, rot). Sleeping stacks wake up
  when hit. Rough but good-looking for towers/crates/debris.
* `Burst(t0, pos, n, speed, spread, up, gravity, life, seed, floor_y, colors, size, kind='cube'|'confetti', drag)`:
  analytic particles — no state. In frame(t): `o = burst.mesh_obj(t)` (add if not None) or `burst.sprites(t, ...)`
  for smoke/dust. Store only the burst parameters in sim and rebuild Burst objects in setup().
For anything else (characters running, cars driving, AI armies) write simple kinematic simulation yourself.

## Game contract (`nbs3d.game.Game`, see example)
```python
class MyGame(Game):
    ID = 'my_game'; NAME = 'Marble Cup 3D'; NAME_RU = 'Гонка шаров 3D'; DESC_RU = '...'; MUSIC = 'race'
    FORMATS = {'countries': {'name_ru': 'Какая страна победит?', 'name_en': 'Which country wins?',
                             'config': {'participant_mode': 'countries', 'count': 16, 'title': ...}}, ...}
    DEFAULTS = {'duration': 45.0, ...}            # cfg = Game.DEFAULTS + DEFAULTS + FORMATS[fmt]['config'] + user config
    def simulate(self): ... return {'duration', 'events', 'lines', ...recordings...}
    def setup(self): ...           # build meshes from self.sim (runs in each render worker)
    def frame(self, t): ... return scene, camera
    def hud(self, img, t): ...     # PIL image 1080x1920 (or smaller preview — scale everything by img.width/1080)
    def title_text(self): return (top, bottom)       # hook shown 0–2.5 s (localised!)
    def cta_text(self): return '...'                  # call-to-action in the last 4 s (localised)
    def music(self): return 'race'
```
* `self.cfg` keys: duration, seed, lang ('en'|'ru'|'kk'), participants (list of names / ISO country codes / dicts),
  participant_mode ('countries'|'names'|'colors'), count, format, title, cta, region + your own keys.
* `self.participants(n)` → list of `{'name', 'flag' (ISO code or None), 'color' (r,g,b)}` already localised.
* `self.tr(en, ru, kk)` picks the language. ALL text shown or spoken must be localised (en/ru/kk).
* `sfx(t, name, gain_db=0, pan=0, pitch=1, **params)` builds a sound event. Add events for EVERY visible action
  (start horn, hits, jumps, crashes, explosions, eliminations, crowd cheers, victory). Throttle dense events
  (max ~15 per second), vary pitch/pan.
* `lines`: commentator lines `(t, text, priority 1..3)` — short (≤ 9 words), exciting, specific to what happens
  ("Brazil takes the lead!", "Germany is OUT!", "Only 3 left!"). 8–20 lines per minute. The pipeline turns them
  into captions (and TTS voice if the user has a key) and schedules them priority-first without overlaps.

## HUD (`nbs3d.hud`)
All functions draw on a PIL image and scale with `img.width/1080`:
`text(img, xy, s, size, color, stroke, anchor='mm', weight)`, `panel(img, box, color_rgba, radius)`,
`flag(img, code, xy, height, anchor)`, `leaderboard(img, rows, xy, width, title, max_rows, k, highlight, lang)`
(rows = dicts name/flag/color/value/out), `banner(img, s, y, k, color, size, sub)`, `counter(img, label, value, xy)`,
`versus(img, left, right, k)`, `countdown(img, n, k)`, `caption(img, s, y, size)`, `name_tag(img, xy, s, color, bg,
size, flag)`, `progress(img, xy, w, k, color, label)`, `winner(img, name, flag, color, k, title, lang)`,
`cta(img, s, k)`, `title_card(img, top, bottom, k)`, `rich_text(img, xy, [(text, colour), ...], size)`.
`nbs3d.assets`: `COUNTRIES`, `country(code)`, `country_name(code, lang)`, `popular(n, region, seed)`,
`flag_rgba(code, height)` (PIL, wavy, for HUD), `flag_rect(code)` (flat numpy RGB for painting on 3D),
`team_colors(n, seed)`, `random_names(n, lang, seed)`.
The pipeline itself draws: the title card (from title_text), commentator captions at ~70% height, and the CTA.
Keep your HUD out of the caption band (y ≈ 1250–1450 at 1080x1920) and away from the very top 150 px and the
bottom 280 px (YouTube UI covers them).

## Audio (`nbs3d.audio`) — names you can use in sfx():
pop click tick bounce thud impact heavy_impact whoosh swoosh explosion big_explosion metal_crash glass_break
wood_break coin ding powerup countdown_beep go_horn cheer crowd_aah boing splash sizzle zap laser sword_clash
arrow magic victory fail drumroll rumble engine siren tire_screech jump land footsteps slide button notification
elimination buzzer fanfare heartbeat clock_ticking wind crowd_ambience fire water_ambience thunder punch
block_place block_break cannon slingshot marble_roll.
Continuous ones take `duration=` (engine also `rpm=` const or [(t,rpm)], footsteps `rate=`, marble_roll `speed=`).
Music styles: race battle funny chase chill build suspense arcade.

## Making it VIRAL (quality bar)
* Second 0–2: a hook — title card question + something already moving (no static start), countdown/start horn.
* Constant motion and camera work: follow cams with smoothing, orbit moves, cuts between 2–4 camera angles every
  3–6 s, dramatic low angles, a slow-motion replay of the key moment (re-read the recording at 0.3x), shakes on
  impacts, close-ups of the leader/winner. Never a static boring frame for more than ~2 s.
* Suspense: lead changes, eliminations, "only 3 left", near misses; the outcome must stay uncertain until the end.
* Clear finish: winner celebration (confetti `Burst(kind='confetti')`, trophy/podium, winner card hud.winner),
  then CTA ("Comment your name to join the next race!" / localised).
* Readability on a phone: big objects, strong colours, outlines, HUD text large; everything important inside the
  centre 900x1400 px.
* Variety from the seed: generate maps/tracks/obstacle layouts/army compositions procedurally; offer 2–4 FORMATS.

## Lessons from Marble Cup (`games/marble_cup.py` = the full reference game — read it after example_drop)
* **Cameras must be validated, not hoped for.** Build a line-of-sight tester for your level geometry (copy
  `_Occluder` from marble_cup.py: ray vs triangles + "is the camera inside the level"). When choosing a shot, try
  candidates in order and take the first that (a) is not inside geometry and (b) actually SEES the subjects; re-check
  every 5 frames and cut away after ~0.3 s of blocked view. Shot list that works: chase (behind+above), top (9–10 m
  above), side (fixed anchor ahead, 4–5 m high so walls don't hide the action), front (on straights only, subjects
  come towards the camera), wide (24 m away, 14 m up, 2.5 s), finish (above the run-out looking back at the line).
* **Aim at the leader + those within ~6 m of it**, never at the mean of a spread-out group (aim lands in empty space).
* Fixed-anchor shots end automatically when the subjects pass the anchor. Cut (no smoothing) on shot changes.
* SphereWorld `friction` acts like SLIDING friction on every contact — for rolling marbles use friction≈0.03,
  rolling_drag≈0.18 and clamp the speed (VMAX≈11 m/s). Merge ALL static geometry into ONE `add_static_mesh` call
  (each call is a separate grid that every ball queries every step). 3 substeps per frame at 30 fps is enough.
* Obstacles must never offer a flat face square to the direction of motion (balls park on it forever): use
  hexagonal posts with a vertical EDGE facing the incoming balls; gaps ≥ 1.4× ball diameter; plus a stall rescue
  (no progress for 1.5 s → small forward + random sideways kick).
* Length/duration control: simulate, measure the winner time, rescale the level length and simulate again (≤3x).
* Big shared meshes (a whole track) = ONE Obj with `groups=` per section → outlines only at section joints.
  Marbles on a floor: `bias=-0.3`. Level of detail by camera distance (icosphere 3 / 2 / 1 at < 9 m / < 24 m / far).
* Elimination formats: eliminate the LAST one(s) at regular times (not at checkpoints — the field spreads out and
  late checkpoints fire after the winner), show the victims 1.3 s before (camera on them + red name tags), then
  a pop (smoke sprites + debris in the victim's colour) + "OUT!" banner + a "next elimination" progress bar.
* Commentary priorities: **3** = key moment (start, eliminations, winner) is kept at its exact time, **2** = important
  (lead change, final stretch) may wait ≤ 1.5 s, **1** = filler (feature hype) may wait ≤ 0.8 s or is dropped.
* Russian lines: never make a verb agree with a participant name (США, Филиппины are plural, names have genders):
  write "Лидер — %s!", "Вылет: %s!", "Победитель — %s!", "Последнее место — %s!". Kazakh/English are fine.
  Participant names in captions are highlighted in gold automatically (`Game.caption_highlights()`).
* The font has NO emoji/symbol glyphs (⚠ ★ ✓ → empty boxes). Use plain letters/digits or draw shapes.
* HUD layout used by marble_cup (1080-unit coordinates): leaderboard xy=(28,220) width 410, 6 rows of 54;
  extra bar at y≈686; banners y≈1040–1060; winner card y=410 with the 3D podium framed below it (tags only for
  2nd/3rd so nothing overlaps the card). Captions are at 0.70 height (1344 px) — keep that band free.
* QA helpers that saved a lot of time: simulate once and pickle the sim; render stills from the pickle
  (`video.stills(..., sim=sim)`, 0.15 s each at scale 0.5); project subject positions with `Renderer.project` to
  debug "empty" frames; print the camera plan per frame.

## Your QA loop (mandatory — "find defects in the frames, fix them, export only when ideal")
1. `python3 tools/render_game.py <id> --format <f> --every 2 --scale 0.5` → stills + contact sheet in
   `out/qa/` (fast, ssaa=1). `--no-overlay` if the HUD module isn't ready yet. LOOK at the sheet AND several
   individual stills at full size with the Read tool.
2. List every defect: wrong sorting/flicker, objects floating/sinking/clipping, things outside the frame,
   unreadable HUD, empty/boring frames, wrong timing vs captions, physics glitches (balls through walls), camera
   inside geometry, text overflow, Russian/Kazakh text issues (run with --lang ru as well). Fix, re-check.
3. Time a few frames at full 1080x1920 ssaa=2 (budget ≤ 250 ms).
4. Final: `python3 tools/render_game.py <id> --format <f> --workers 1` → `out/samples/<id>_<f>.mp4`
   (keep samples 30–45 s to save CPU; the machine has only 2 cores shared by the whole team — use --workers 1
   and preview at --scale 0.5). Check the report's `problems` list (black/frozen frames) and look at a final
   contact sheet extracted with ffmpeg.
