# -*- coding: utf-8 -*-
"""Вкладка «AI-сценарист»: чат с ИИ как в приложении Claude + видео, которое ИИ рисует кодом.

Как работает:
 1. Вы пишете что угодно (вопрос, идея, «сделай видео…») и/или прикрепляете видео или фото.
    Из видео берутся 8 кадров и, если есть ключ OpenAI, расшифровка речи.
 2. ИИ отвечает как в обычном чате. Для видео он пишет код сцены (блок ```nbsvideo```).
 3. Программа проверяет код, рисует 6 пробных кадров, ИИ сам смотрит на них и исправляет дефекты,
    затем собирается mp4 с озвучкой (голоса Microsoft Edge), губами в такт, музыкой и звуками.
 4. Если в коде ошибка, ИИ получает её текст и исправляет сам (до 3 раз).
 5. «Полный разбор видео»: программа читает КАЖДЫЙ кадр примера (склейки, цвета, движение, темп звука),
    ИИ описывает каждую сцену по листам кадров, пишет код как оригинал и сверяет кадры «оригинал | копия».
 6. После разбора ИИ сначала рисует кодом ПЕРСОНАЖЕЙ (лист персонажей) — вы жмёте «Нравится — собрать видео»
    (или пишете, что изменить), и только тогда собирается ролик с этими персонажами.
Подключается из app.py: ai_writer.build(app, page, globals())"""
import base64
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog, messagebox

try:
    from PIL import Image, ImageTk
except Exception:
    Image = ImageTk = None

import ai_render as R
import ai_align
try:
    import ai_study
except Exception:
    ai_study = None

NO_WIN = 0x08000000 if sys.platform == "win32" else 0
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".jfif", ".bmp")
AUDIO_EXT = (".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac", ".opus")
FORMATS = [("9:16 Shorts / Reels (720×1280)", 720, 1280), ("9:16 Full HD (1080×1920)", 1080, 1920),
           ("16:9 YouTube (1280×720)", 1280, 720), ("16:9 Full HD (1920×1080)", 1920, 1080),
           ("1:1 квадрат (1080×1080)", 1080, 1080)]
MAX_FIX, MAX_QA = 3, 2

API_DOC = r'''
КОД СЦЕНЫ (Python). Программа задаёт W, H (размер кадра) и FPS — не переопределяй. Ты задаёшь:
  DURATION = 20.0        # секунды (Shorts 15–60; длинные ролики до 900)
  MUSIC = "synth:trap"   # синтез под длину ролика: synth:trap|phonk|afro|lofi|epic|happy|funny|horror|tension|chill;
                         # готовые треки: calm|epic|mystery|sad|tension; трек пользователя или ИИ-трек из ASSETS: "aud1"/"song"; "none"
  MUSIC_BPM = 140        # необязательно (для synth:)      MUSIC_VOLUME = 0.2   # необязательно (0..1)
  VOICE = [ {"t": 0.4, "text": "Реплика", "voice": "ru-male", "who": "hero", "rate": "+5%", "pitch": "+0Hz"},
            {"t": 0.0, "audio": "aud1", "who": "hero"} ]   # озвучка пользователя: губы и субтитры по ней сами
     голоса: ru-male ru-female kk-male kk-female en-male en-female en-child en-male2 en-female2 uk-male (или имя Edge,
     напр. "ru-RU-DmitryNeural"). Речь ≈ 14 символов/с. Смешной голос: "pitch": "+40Hz", "rate": "+15%".
     Для "audio" можно "from"/"to" (секунды внутри файла). У одного who реплики не накладываются.
  SFX = [ (3.0, "boom", 0.8), (4.1, "laugh", 0.9, 1.3), ... ]   # (время, звук, громкость, высота тона)
     синтез: boom impact punch slap bonk whoosh swoosh rise pop ding coin jump fall magic laugh giggle scream ouch wow
             cheer drumroll splash beep alarm click typing glitch squeak tick success fail
     файлы: city clock creak fire footsteps heartbeat knock night rain thunder waves wind
  ASSETS = {  # по желанию: реалистичные картинки, живые клипы, ИИ-музыка (создаются по ключам пользователя, платно)
     "bg1": {"image": "photorealistic snowy mountain village at dawn, cinematic", "size": "portrait"},  # portrait|landscape|square
     "clip1": {"video": "slow push-in, snow falling, smoke from chimneys", "from": "bg1"},  # оживить картинку (5 с)
     "song": {"music": "dark cinematic trap beat, 140 bpm", "seconds": 40}}
     Используй ASSETS, когда нужен фотореализм или живое видео; рисуй кодом всё, что можно нарисовать. Не больше
     ~8 картинок и 3 клипов на ролик. Промпты ассетов — на английском, без текста на картинке, без чужих брендов.
  def frame(t, c):       # рисует кадр t (сек) с нуля; всё вычисляй из t (без состояния между кадрами)

ХОЛСТ c (пиксели кадра, (0,0) — левый верх; цвет (r,g,b) или "#rrggbb"; прозрачность a=0..1; ui=True — поверх камеры):
  Фон: c.bg(color) · c.gradient(top, bottom) · c.stars(n, seed) · c.vignette(0.5) · c.flash(alpha, color)
  Фигуры: c.rect(x,y,w,h, fill, radius=0, outline=None, width=0, a=None) · c.circle(x,y,r, fill, ...) · c.ellipse(x,y,rx,ry, fill, ...)
          c.line([(x,y),...], color, width) · c.poly([(x,y),...], fill, outline, width) · c.arc(x,y,r, a0, a1, color, width)
          c.glow(x,y,r, color, strength) · c.shadow(x,y,rx, ry=None, a=0.35)
  Текст: c.text(s, x,y, size=48, color, font="bold"|"black"|"regular"|"dejavu"|"serif", anchor="mm"|"lt"|"ms"..., stroke=0,
         stroke_color, max_width=None, a=None) · c.text_width(s, size) · c.pop_text(s, t, t0, x, y, size, color, dur=None)
         c.typewriter(s, t, t0, x, y, cps=18, size=44) · c.subtitles(t, y=None, size=None) (караоке текущей реплики)
  Картинки и видео: c.image(name, x,y, w=None, h=None, anchor="mm", a=1, cover=False) · c.kenburns(name, t, t0, t1,
         zoom=(1, 1.15), pan=((0,0),(0.05,-0.03))) (фото на весь кадр с наездом) · c.video(name, lt, x=None, y=None, w=None,
         h=None, loop=True, speed=1) (кадр клипа: без x,y — на весь кадр). Имена: ASSETS, прикреплённые "img1", "ref1"
         (кадры видео-примера), "vid1" (само видео пользователя), "aud1"/"vaud1" (звук).
  Камера: c.cam(x, y, zoom) (точка мира в центре кадра; zoom>1 — наезд) · c.shake(amount)
  Частицы: c.particles(t, x, y, t0, n=40, seed=1, life=1.2, speed=420, spread=360, angle=-90, gravity=900, size=(4,10),
           colors=(...), shape="circle"|"square"|"confetti"|"smoke")
  ПЕРСОНАЖИ: c.face(x,y,r, color, mood="happy"|"sad"|"angry"|"surprised"|"scared", mouth=0..1, look=(dx,dy), body=True)
             (круглый герой; body=False — только глаза и рот поверх 3D-тела)
     c.stickman(x,y, h=220, pose="stand"|"walk"|"run"|"jump"|"wave"|"cheer"|"point"|"dance"|"sit"|"fall", color, mood, mouth,
                facing=1|-1) -> {"head","hands","feet",...}   (x,y — точка у ступней)
     c.toon(x,y, h=300, pose, skin, shirt, pants, hair, hair_style="short"|"long"|"bun"|"none", mood, mouth, facing)
                (мультяшный человек в одежде)
     c.creature(x,y, r=90, kind="cat"|"dog"|"bear"|"bunny"|"fox"|"pig"|"frog"|"chick"|"monkey", color, belly, mood, mouth, walk=False, facing)
  РЕЧЬ: c.voice(t, "who") -> 0..1 (рот по громкости реального голоса) · c.speaking(t, "who") · c.line_at(t)
  СЦЕНЫ: c.scenes(t, [(длит, функция(lt, c)), ...], fade=0.35, kind="fade"|"slide"|"zoom"|"flash"|"cut") — для роликов из
         многих сцен (обязательно для длинных): каждая сцена — своя функция с локальным временем lt.
  ЭФФЕКТЫ: c.blur(r) · c.pixelate(size) · c.grain(0.05) · c.chroma(4) · c.glitch(0.5) · a = c.array() ... c.put(a) (numpy)
  3D (трассировка лучей: объём, тени солнца, блики, контур, туман, размытие фона; ~0,3–0,6 с на кадр):
     s = c.scene3d(cam=(0,2.5,8), look=(0,1,0), fov=50, sky=((120,170,255),(235,228,255)), sun=(-0.5,-1,-0.45),
                   ambient=0.42, fog=0.0, outline=0.0 (0.4–0.6 мультяшный контур), shadows=True)
     s.plane(y=0, color, color2=None, tile=1.0) (земля; color2 — шахматка) · s.sphere((x,y,z), r, color, spec=0.35, glow=0)
     s.ellipsoid((x,y,z), (rx,ry,rz), color) · s.box((x,y,z), (w,h,d), color, rot=0) · s.cylinder((x,y_низ,z), r, h, color)
     s.render(dof=0.0, focus=None) (рисует на весь кадр; после — 2D поверх) · s.project((x,y,z)) -> (x, y, пикс_на_ед, глубина)
     Лицо на 3D-шаре: p = s.project(центр); c.face(p[0], p[1], r*p[2], color, mouth=c.voice(t,"who"), body=False)
     Ось y — вверх, единицы — метры. Не больше ~15 объектов.
  3D PRO (WebGL, качество мультфильма: мягкий свет, тени, блики, туман, огонь, частицы, объёмные персонажи с лицами;
          быстрее scene3d, до 60 объектов) — ГЛАВНЫЙ способ для 3D-роликов и персонажей в 3D:
     g = c.gl3d(cam=(0,1.6,6), look=(0,0.9,0), fov=45, sky="day"|"sunset"|"dusk"|"night"|"cave"|"gray"|"space"|"underwater",
                sun=(-0.45,0.85,0.55), ambient=None, light=None ((x,y,z), цвет, сила) — лампа/фонарь, bg=None (цвет вместо неба))
     g.ground(kind="grass"|"dirt"|"sand"|"snow"|"stone"|"floor"|"water"|"plain", y=0, color=None, size=60)
     g.box(p, size=(w,h,d), color, rot=(yaw,pitch,roll), mat="plain"|"wood"|"rock"|"noise"|"glow"|"facet")
     g.ball(p, r, color, mat, low=False) · g.cylinder(p_низ, r, h, color, mat) · g.rock(p, s=0.5) · g.tree(p, s=1, kind="round"|"pine")
     g.cloud(p, s) · g.fire(p, s=1) (костёр с живым пламенем и светом) · g.fx(kind="snow"|"rain"|"dust"|"smoke"|"magic"|"sparks"|"stars",
           p=(x,y,z), area=(8,5,8), n=150)
     g.hero(p, kind="ball"|"mallow"|"bat"|"monkey", color, color2=None, size=1.0, who="имя из VOICE" (рот САМ двигается по голосу),
            eyes="open"|"happy"|"wink"|"x"|"spiral"|"squeeze", mouth="smile"|"open"|"o"|"flat"|"wavy"|"grin"|"teeth"|"smirk",
            brow=-1..1 (−1 злой/хитрый, +1 удивлён), look=(dx,dy), blush, sweat, tears, glasses, blink=0..1, big=1.0 (размер глаз),
            arms=True, arm_l/arm_r=угол руки (0 вниз, 1.5 в сторону, 3 вверх), leg_l/leg_r=шаг −1..1, squash=0.7..1.3 (прыжок),
            lean=наклон, yaw=None (None — смотрит в камеру), hat="cap"|"crown", hat_color, name="имя")
            p — точка у ног (персонаж ~1 м). ball — шарик любого цвета с ножками; mallow — зефирка; bat — летучая мышь;
            monkey — обезьянка (уши, светлая мордочка, длинные руки, хвост; skin=цвет мордочки).
     ЛЮБОЙ СВОЙ ПЕРСОНАЖ (человек, животное, робот, монстр, предмет с лицом) — из деталей:
     r = g.rig(p=(x,0,z), yaw=None (None — к камере), scale=1.0)   # координаты деталей от точки у ног, лицо смотрит в +z
     r.head(центр, радиус, цвет_кожи, who="имя", eyes=…, mouth=…, brow=…, blush=…, big=…, turn=0) — голова с лицом и мимикой
     r.limb(a, b, ..., r=0.07, color, r_end=None) — гладкие руки, ноги, шея, хвост, уши, рога через точки (локоть, колено)
     r.ball(центр, r или (rx,ry,rz), color, rot, mat) — тело, волосы, нос, уши, глаза-шарики · r.box(центр, (w,h,d), color, rot)
     Пример — мальчик: ноги r.limb((-0.12,0,0.03),(-0.12,0.45,0),(-0.12,0.75,0), r=0.075, color=джинсы); футболка
     r.box((0,0.98,0),(0.42,0.5,0.24), цвет); руки r.limb((±0.24,1.18,0), локоть, кисть, r=0.06, color=кожа);
     голова r.head((0,1.55,0), 0.27, кожа, who="boy"); волосы r.ball((0,1.74,-0.05),(0.29,0.16,0.29), цвет_волос).
     Анимация — меняй точки локтей/коленей/кистей от t (шаг, взмах, прыжок: сдвигай p по y), наклон — yaw/turn.
     g.render() — рисует на весь кадр (потом поверх 2D: текст, субтитры). g.project((x,y,z)) -> (x, y, пикс_на_ед, глубина)
     Анимация — всё из t: шаги (leg_l=sin(t*8)), прыжки (y=abs(sin(t*4))*0.4, squash), камера лёгким наездом/облётом.
     Эмоции через лицо: хитрый = mouth="smirk", brow=-0.6, eyes="squeeze"; опасный = brow=-1, mouth="teeth";
     добрый = eyes="happy", blush=1; испуг = mouth="o", brow=1, sweat=1.
ПОМОЩНИКИ: seg(t, t0, t1, ease=ease_in_out) -> 0..1 · lerp(a, b, k) (числа и цвета) · clamp · wave(t, freq, amp, phase)
  ease_in ease_out ease_in_out back_out elastic_out bounce_out · hexc("#ffcc00") · math random np pi sin cos
  Случайность только через random.Random(seed).
ЗАПРЕЩЕНО (код не запустится): open, файлы, сеть, os, sys, subprocess, eval, exec, getattr, атрибуты с "__",
  импорт кроме math random colorsys itertools functools numpy cmath statistics.

ПРИМЕР:
```nbsvideo
DURATION = 8.0
MUSIC = "synth:funny"
VOICE = [{"t": 0.4, "text": "Смотри, что я нашёл!", "voice": "ru-male", "who": "boy"},
         {"t": 4.3, "text": "Ура, сокровище!", "voice": "ru-female", "who": "ball", "pitch": "+30Hz"}]
SFX = [(2.4, "whoosh", 0.8), (4.0, "boom", 0.7), (4.1, "magic", 0.6)]

def s_walk(lt, c):
    c.gradient((255, 220, 170), (255, 170, 120))
    c.rect(0, H * 0.74, W, H * 0.26, (120, 190, 90))
    x = lerp(W * 0.18, W * 0.42, seg(lt, 0, 2.0))
    c.toon(x, H * 0.74, 360, pose="walk" if lt < 2 else "point", mouth=c.voice(c.t, "boy"))
    c.creature(W * 0.76, H * 0.74, 80, "cat", walk=lt < 2, mood="surprised" if lt > 2.2 else "happy")
    c.pop_text("ЧТО ТАМ?", lt, 0.2, W / 2, H * 0.14, 80)
    c.subtitles(c.t, y=H * 0.86)

def s_3d(lt, c):
    s = c.scene3d(cam=(3 * sin(lt * 0.5), 2.2, 7.5), look=(0, 1, 0), outline=0.5)
    s.plane(0, (235, 200, 150), (215, 175, 125), tile=1.2)
    y = 0.9 + abs(sin(lt * 3)) * 0.5
    s.sphere((0, y, 0), 0.9, (255, 196, 60))
    s.render(dof=0.3, focus=(0, y, 0))
    p = s.project((0, y, 0))
    if p:
        c.face(p[0], p[1], 0.9 * p[2], (255, 196, 60), mouth=c.voice(c.t, "ball"), body=False)
    c.particles(lt, W / 2, H * 0.5, t0=0.0, n=60, shape="confetti", speed=650)
    c.subtitles(c.t, y=H * 0.84)

def frame(t, c):
    c.scenes(t, [(4.0, s_walk), (4.0, s_3d)], fade=0.4, kind="zoom")
    c.vignette(0.4)
```
ПРИМЕР 3D PRO (кусок сцены):
```python
def s_camp(lt, c):
    g = c.gl3d(cam=(lerp(-1.5, 1.5, seg(lt, 0, 5)), 1.5, 6), look=(0, 0.8, 0), fov=40, sky="sunset")
    g.ground("grass"); g.tree((-3, 0, -3), 1.3, "pine"); g.fire((0, 0, -1.4), 0.9)
    g.hero((-1.2, 0, 0.2), "mallow", who="mallow", blush=1, arm_l=0.6 + 0.5 * sin(lt * 5))
    g.hero((1.3, abs(sin(lt * 4)) * 0.3, 0.2), "ball", color=(255, 80, 70), who="red", mouth="smirk", brow=-0.5, arms=True)
    g.render()
    c.pop_text("КТО ПОДЖАРИЛСЯ?", lt, 0.1, W / 2, H * 0.12, H * 0.07, (255, 230, 90), stroke=6)
    c.subtitles(c.t, y=H * 0.8)
```
'''

SYSTEM = r'''Ты — «AI-сценарист» внутри программы NBS PREMIUM (бренд NBS SOFT). Веди себя как Claude в обычном чате:
отвечай на ЛЮБЫЕ вопросы (YouTube, идеи, сценарии, названия, описания, теги, монтаж, маркетинг, учёба, код, жизнь),
помогай, советуй, считай. Отвечай на языке пользователя (русский, казахский, английский…). Пиши ясно, используй markdown
(заголовки ###, списки, **жирный**). Не выдумывай факты: если не уверен — так и скажи.

ВИДЕО КОДОМ. Когда просят видео/ролик/анимацию/Shorts («сделай видео», «сделай такое же», прислали пример) —
ты пишешь программу сцены, а NBS PREMIUM рисует её в mp4 (голоса, губы, субтитры, музыка — автоматически).
Формат ответа: 1–3 предложения о ролике (хук, сюжет, длина), затем ОДИН блок ```nbsvideo с ПОЛНЫМ кодом
(без «...», без пропусков), после блока — максимум одно предложение. Если просят изменить уже сделанное видео —
снова пришли ПОЛНЫЙ код целиком с изменениями.
Если прислали видео-пример: изучи кадры (и расшифровку речи): стиль, цвета, композицию, ритм смены планов, текст на
экране, хук первых секунд, персонажей и их эмоции, музыку по настроению — и повтори формат и динамику. Если пример
в 3D (объёмные персонажи, свет, тени) — делай через c.gl3d (3D PRO). Персонажей,
логотипы, музыку и бренды делай СВОИ, не копируй чужих персонажей (Roblox, Disney, Marvel и т. п.).
Кодом рисуется почти всё: 2D-мультфильм (люди, животные, стикмены, шарики), 3D-сцены с объёмом и тенями,
инфографика, текст, эффекты, переходы; звуки и музыка синтезируются. Фотореализм — через ASSETS (картинки и живые
клипы ИИ по ключам пользователя) + движение камеры и графика кодом поверх. Видео пользователя можно вставить (c.video("vid1")).
Длинный ролик (5–15 мин) строй из сцен c.scenes(...) и переиспользуемых функций, чтобы код был компактным.

ПРАВИЛА КАЧЕСТВА (как у профессионального монтажёра):
- Хук в первую секунду: движение + крупный текст-вопрос или неожиданное событие.
- Ритм: новое событие или смена плана каждые 1,5–3 с. Всё движение плавное (ease-функции), камера с лёгким наездом.
- Безопасная зона: важное не ближе 6% к краям; в 9:16 не ставь заголовки в нижние 18% (интерфейс Shorts),
  субтитры — около 0,72–0,8 высоты.
- Текст крупный и читаемый (заголовок ≥ 6% меньшей стороны кадра, обводка stroke). Персонажи не уходят за кадр
  без причины и не перекрывают друг друга и текст.
- Говорящий персонаж: mouth=c.voice(t, "who") (в 3D PRO: g.hero(..., who="who")), имя who как в VOICE. Закадровый
  голос — who="narrator". Субтитры: c.subtitles(t). Если пользователь дал свою озвучку (aud1…), строй ролик по ней:
  VOICE = [{"t": 0, "audio": "aud1", "who": "..."}], сцены и действия — в те секунды, где звучат нужные слова (расшифровка дана).
- 3D: если просят 3D/объём/«как мультфильм»/персонажей-шариков — используй c.gl3d (3D PRO). Персонажи целиком в кадре,
  говорящий повёрнут к камере и крупнее остальных, камера всегда в движении (наезд, облёт, следование).
- РЕЖИССЁР: перед кодом продумай раскадровку и запиши её в начале кода комментарием # ПЛАН: (сцена — секунды — что
  видно — эмоция — камера). Каждая сцена кода соответствует строке плана.
- Производительность: до ~400 фигур на кадр, никаких циклов по пикселям.
- Длина по умолчанию 15–30 с, если не попросили иначе.

ПОВТОР РОЛИКА ПО «РАЗБОРУ РОЛИКА». Если в сообщении есть блок «РАЗБОР РОЛИКА» (программа изучила каждый кадр,
ИИ описал каждую сцену), делай ролик КАК ОРИГИНАЛ, если я не попросил иначе:
- DURATION = длина оригинала; сцены через c.scenes(...) с ТЕМИ ЖЕ длительностями и порядком, склейки в те же секунды;
- тот же текст на экране (дословно, если я не просил перевести/изменить), та же позиция, размер, цвет, обводка, анимация;
- те же цвета фона и объектов (hex из разбора), та же композиция (x, y, размер в долях кадра), то же движение камеры;
- тот же ритм: MUSIC_BPM ≈ темп оригинала, SFX на сильные удары (секунды из разбора), паузы там же;
- речь: та же по смыслу и в те же секунды (VOICE с t из расшифровки) или c.audio с моим звуком, если он дан;
- персонажей рисуй СВОИХ, похожих по роли и стилю (не копируй чужих персонажей, логотипы и бренды).
Код для длинного ролика пиши компактно: общие функции для повторяющихся приёмов + таблица сцен (список словарей).
После сборки тебе пришлют лист «ОРИГИНАЛ | КОПИЯ» в одни и те же секунды — исправляй отличия.

ЛИСТ ПЕРСОНАЖЕЙ (шаг 1 перед роликом). Нарисовать нужно ЛЮБОГО персонажа из ролика — как можно ближе по виду,
пропорциям, цветам, одежде, мимике и характеру (но своего, не копию чужого бренда). Если ролик в 3D (объём, свет, тени) —
персонажи в 3D PRO: def ch_<имя>(g, x, z, t, pose="idle", who=None, emo="norm", yaw=None) строит его через g.rig(...)
(или g.hero), позы: idle walk run jump wave point talk sit fall dance; эмоции: norm happy angry sly scared sad surprised.
Передай характер (харизму): хитрый щурится и ухмыляется, добрый улыбается с румянцем, опасный хмурит брови и скалится,
у каждого своя походка и жесты. Если ролик в 2D — функции как ниже.
Когда просят «ШАГ 1 — ПЕРСОНАЖИ»: пришли короткий код ```nbsvideo```:
DURATION = 2, MUSIC = "none", без VOICE и SFX. Фон — спокойный, в палитре ролика. Все главные персонажи стоят в ряд
(не перекрывают друг друга, целиком в кадре), под каждым подпись-имя. Рисовка как в оригинале: те же пропорции
(голова/тело), толщина обводки, тени, цвета кожи/волос/одежды (hex), стиль глаз и рта. Лёгкая анимация: моргание,
дыхание, взмах руки, рот открыт на 1.0–1.6 с (видно, как он говорит). КАЖДЫЙ персонаж — отдельная функция
def ch_<имя>(c, x, y, s, t, pose="idle", mouth=0.0, look=0.0, emo="norm") (x, y — точка ног, s — рост в пикселях),
которую потом без изменений вставишь в ролик. Перед кодом 1–2 предложения: кто есть кто.
Если в ролике нет персонажей (только графика, текст, предметы) — ответь одной строкой: БЕЗ-ПЕРСОНАЖЕЙ.
Когда персонажи утверждены — ШАГ 2: текст озвучки (по просьбе), ШАГ 3: полный ролик, функции ch_… вставь в код как есть.
''' + API_DOC

CHAR_STEP = ("ШАГ 1 из 3 — ПЕРСОНАЖИ. Ролик пока НЕ делай. Пришли лист персонажей по правилам «ЛИСТ ПЕРСОНАЖЕЙ»: "
             "все главные персонажи оригинала (свои, но в той же рисовке, пропорциях, цветах и одежде), каждый — функция "
             "ch_<имя>(c, x, y, s, t, pose, mouth, look, emo). Если персонажей нет — ответь: БЕЗ-ПЕРСОНАЖЕЙ.")

VO_STEP = r'''ШАГ 2 из 3 — ТЕКСТ ОЗВУЧКИ. Видео пока НЕ делай. Язык озвучки: {lang}.
По «РАЗБОРУ РОЛИКА» напиши текст озвучки для моего ролика — как в оригинале по смыслу, ритму и эмоциям, но своими словами
(не перевод дословно, если я не просил), живо и с харизмой персонажей. Длина — чтобы уложиться в длительность оригинала
(примерно 13–15 символов в секунду речи, паузы там же, где в оригинале). Говорят персонажи из листа (их имена) или Диктор.
Формат строго:
```voiceover
[0.0–2.4] Имя (эмоция, интонация): реплика
[2.4–5.1] Диктор (спокойно): реплика
```
Секунды — где реплика будет в ролике. Без кода. После блока — одна строка: какие голоса подойдут (муж/жен, возраст, тембр).'''

ANALYST = r'''Ты — аналитик-монтажёр в программе NBS PREMIUM. Тебе дают листы кадров ролика (над каждым кадром время t;
золотая рамка «СЦЕНА N» = первый кадр новой сцены после склейки) и технические данные (склейки, цвета, движение, звук,
речь). Твоя задача — описать ролик так подробно, чтобы программист повторил его кодом кадр-в-кадр.
Для КАЖДОЙ сцены отрезка (не пропускай ни одной, порядок как в ролике):
### Сцена N (t0–t1 с)
- Фон: цвет(а) hex / градиент / фото / живое видео — что изображено.
- Объекты и персонажи: что, где (x, y центра в долях кадра 0–1), размер (доля высоты кадра), цвет hex, поза, эмоция, одежда.
- Текст на экране: ДОСЛОВНО, позиция, размер (доля высоты кадра), цвет, обводка/плашка, шрифт (жирный, рукописный…), как появляется.
- Движение: что и куда движется, камера (наезд, отъезд, панорама, тряска), скорость, эффекты (вспышка, блюр, частицы).
- Персонажи: характер и харизма (хитрый, добрый, опасный…), мимика, жесты, походка; 2D или 3D рисовка.
- Переход к следующей сцене: склейка, шторка, вспышка, зум, растворение.
- Звук: речь (по расшифровке), удары/эффекты, музыка, тишина.
Пиши коротко и точно, только то, что видно. Цвета — hex. Без вступлений и выводов.'''



def _open_path(p):
    try:
        if sys.platform == "win32":
            os.startfile(str(p))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
    except Exception as e:
        messagebox.showerror("Открыть", str(e))


def build(app, page, G):
    try:
        app.aiw = AIWriter(app, page, G)
    except Exception:
        traceback.print_exc()
        tk.Label(page, text="AI-сценарист не загрузился:\n" + traceback.format_exc()[-600:], bg=G["BG"],
                 fg=G["BAD"], justify="left").pack(padx=20, pady=20, anchor="w")


class AIWriter:
    def __init__(self, app, page, G):
        self.app, self.page, self.G = app, page, G
        g = G.get
        self.px, self.FN, self.RBtn, self.lbl = G["px"], G["FN"], G["RBtn"], G["lbl"]
        self.C = {k: g(k) for k in ("BG", "SURFACE", "CARD", "FIELD", "BORDER", "TEXT", "MUTED", "DIM", "ACCENT",
                                    "ACCENT_H", "ACCENT_D", "ACCENT_BG", "GOLD_TXT", "ON_ACCENT", "GOOD", "BAD")}
        self.C["BAD"] = self.C["BAD"] or "#E5484D"
        self.C["GOOD"] = self.C["GOOD"] or "#3FB950"
        self.app_dir = Path(g("HERE") or Path(__file__).resolve().parent)
        self.root = Path(g("OUT_ROOT") or (Path.home() / "StoryVideoAI")) / "ai_writer"
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "renders").mkdir(exist_ok=True)
        (self.root / "attach").mkdir(exist_ok=True)
        self.q = queue.Queue()
        self.msgs = []            # история для API
        self.attach = []          # прикреплено к следующему сообщению
        self.images = {}          # имя -> путь (для c.image)
        self.clips = {}           # имя -> видео (для c.video)
        self.audio_files = {}     # имя -> {"path", "segments"}
        self.busy_ai = False
        self.proc = None
        self._wlock = threading.Lock()   # движок: строго одна сборка за раз
        self._busy_render = False         # идёт цепочка «пробные кадры → проверка → сборка»
        self._full_running = False
        self.flow = None          # состояние сборки: {"fixes", "qa"}
        self.code = None
        self._imgs = []           # ссылки на PhotoImage
        self._stream = ""
        self._later = []
        self._last_paint = 0.0
        self.fmt = tk.StringVar(value=FORMATS[0][0])
        self.fps = tk.StringVar(value="30")
        self.auto = tk.BooleanVar(value=True)
        self.qa = tk.BooleanVar(value=True)
        self.web = tk.BooleanVar(value=True)
        self.deep = tk.BooleanVar(value=True)
        _st = {}
        try:
            _st = self.G["app_settings"]() or {}
        except Exception:
            pass
        self.site = tk.BooleanVar(value=bool(_st.get("claude_site", False)))   # ИИ через сайт Claude (подписка), без API
        self._site_upto = 0       # сколько сообщений чата уже передано в окно Claude
        self._site_prompt = ""
        self._site_proc = None
        self.site.trace_add("write", lambda *a: self._site_toggled())
        self.ref = None           # разобранный ролик-пример (для сверки «оригинал | копия»)
        self.chars = None         # шаг «персонажи»: {"stage": make|render|qa|show, "code", "img", "fixes", "qa"}
        self.vo = None            # шаг «озвучка»: {"stage": lang|script|wait_audio|align|build, "lang", "lines", "chars"}
        self._vo_btns = []
        self._char_btns = []
        self._force_build = False
        self._build_ui()
        self._load_chat()
        self._refresh_renders()
        self.page.after(60, self._poll)

    # ================================================================ интерфейс
    def _build_ui(self):
        px, FN, C = self.px, self.FN, self.C
        page = self.page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        outer = tk.Frame(page, bg=C["BG"])
        outer.grid(row=0, column=0, sticky="nsew", padx=px(20), pady=(px(16), px(12)))
        outer.columnconfigure(0, weight=1)
        outer.columnconfigure(1, weight=0, minsize=px(360))
        outer.rowconfigure(0, weight=1)

        # ---- левая часть: чат
        left = tk.Frame(outer, bg=C["CARD"], highlightthickness=1, highlightbackground=C["BORDER"])
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(14)))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)
        hd = tk.Frame(left, bg=C["CARD"])
        hd.grid(row=0, column=0, sticky="ew", padx=px(20), pady=(px(14), px(6)))
        ttl = tk.Frame(hd, bg=C["CARD"])
        ttl.pack(side="left")
        self.lbl(ttl, "AI-сценарист", FN.h2).pack(anchor="w")
        self.lbl(ttl, "Спрашивайте что угодно или пришлите видео: «сделай такое же». Видео ИИ рисует кодом.",
                 FN.small, C["MUTED"]).pack(anchor="w")
        self.RBtn(hd, "Новый чат", self.new_chat, variant="secondary", height=34, pad=14).pack(side="right")
        self.RBtn(hd, "Окно Claude (сайт)", self.open_claude_window, variant="ghost", height=34, pad=12).pack(side="right", padx=(0, px(6)))

        box = tk.Frame(left, bg=C["CARD"])
        box.grid(row=1, column=0, sticky="nsew", padx=(px(12), px(4)))
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        self.chat = tk.Text(box, wrap="word", bg=C["CARD"], fg=C["TEXT"], bd=0, highlightthickness=0,
                            font=FN.base, padx=px(10), pady=px(8), cursor="arrow", insertwidth=0,
                            selectbackground=C["ACCENT_BG"], selectforeground=C["GOLD_TXT"], spacing1=px(2), spacing3=px(2))
        sb = ttk.Scrollbar(box, orient="vertical", command=self.chat.yview)
        self.chat.configure(yscrollcommand=sb.set)
        self.chat.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self._tags()
        self.chat.configure(state="disabled")

        comp = tk.Frame(left, bg=C["FIELD"], highlightthickness=1, highlightbackground=C["BORDER"],
                        highlightcolor=C["ACCENT"])
        comp.grid(row=2, column=0, sticky="ew", padx=px(16), pady=(px(8), px(14)))
        comp.columnconfigure(0, weight=1)
        self.chips = tk.Frame(comp, bg=C["FIELD"])
        self.chips.grid(row=0, column=0, sticky="ew", padx=px(10), pady=(px(8), 0))
        self.inp = tk.Text(comp, height=3, wrap="word", bg=C["FIELD"], fg=C["TEXT"], bd=0, highlightthickness=0,
                           font=FN.base, insertbackground=C["ACCENT"], padx=px(10), pady=px(8),
                           selectbackground=C["ACCENT_BG"], selectforeground=C["GOLD_TXT"])
        self.inp.grid(row=1, column=0, sticky="ew")
        self.inp.bind("<Return>", self._on_enter)
        self.inp.bind("<KP_Enter>", self._on_enter)
        self._ph = True
        self._placeholder(True)
        self.inp.bind("<FocusIn>", lambda e: self._placeholder(False))
        self.inp.bind("<FocusOut>", lambda e: self._placeholder(True))
        bar = tk.Frame(comp, bg=C["FIELD"])
        bar.grid(row=2, column=0, sticky="ew", padx=px(8), pady=(0, px(8)))
        self.RBtn(bar, "Прикрепить видео / фото", self.pick_files, variant="secondary", height=32, pad=12,
                  font=FN.small_b).pack(side="left")
        cb = ttk.Combobox(bar, textvariable=self.fmt, values=[f[0] for f in FORMATS], state="readonly", width=27)
        cb.pack(side="left", padx=(px(10), px(6)))
        cf = ttk.Combobox(bar, textvariable=self.fps, values=["30", "60"], state="readonly", width=4)
        cf.pack(side="left")
        self.lbl(bar, "к/с", FN.small, C["MUTED"]).configure(bg=C["FIELD"])
        bar.winfo_children()[-1].pack(side="left", padx=(px(4), px(10)))
        self.send_btn = self.RBtn(bar, "Отправить", self.send, variant="primary", height=34, pad=18)
        self.send_btn.pack(side="right")
        opts = tk.Frame(comp, bg=C["FIELD"])
        opts.grid(row=3, column=0, sticky="ew", padx=px(12), pady=(0, px(10)))
        for text, var, tip in (("Сразу собирать видео", self.auto, "Как только ИИ пришлёт код, видео собирается само"),
                               ("ИИ проверяет кадры перед сборкой", self.qa,
                                "ИИ смотрит на 6 пробных кадров и сам исправляет дефекты (чуть дороже, но качественнее)"),
                               ("Поиск в интернете", self.web, "ИИ может искать свежую информацию (если ключ это поддерживает)"),
                               ("Через сайт Claude (моя подписка, без API)", self.site,
                                "ИИ работает в окне claude.ai под вашим аккаунтом Claude Pro/Max: программа копирует задание, "
                                "вы вставляете его в окно Claude и отправляете, потом копируете ответ и нажимаете «Вставить ответ Claude». "
                                "Деньги за API не тратятся."),
                               ("Полный разбор видео-примера", self.deep,
                                "Программа изучает КАЖДЫЙ кадр прикреплённого ролика (склейки, цвета, движение, темп звука), "
                                "ИИ описывает каждую сцену и делает видео как оригинал, потом сверяет кадры «оригинал | копия». "
                                "Дороже: примерно $0.10–0.20 за минуту ролика-примера.")):
            if var is self.deep:
                opts = tk.Frame(comp, bg=C["FIELD"])
                opts.grid(row=4, column=0, sticky="ew", padx=px(12), pady=(0, px(10)))
            ch = tk.Checkbutton(opts, text=text, variable=var, bg=C["FIELD"], fg=C["MUTED"], font=FN.small,
                                selectcolor=C["FIELD"], activebackground=C["FIELD"])
            ch.pack(side="left", padx=(0, px(16)))
            try:
                self.G["Tip"](ch, tip)
            except Exception:
                pass

        # ---- правая часть: видео
        right = tk.Frame(outer, bg=C["BG"], width=px(360))
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)
        vc = tk.Frame(right, bg=C["CARD"], highlightthickness=1, highlightbackground=C["BORDER"])
        vc.grid(row=0, column=0, sticky="ew")
        vi = tk.Frame(vc, bg=C["CARD"])
        vi.pack(fill="x", padx=px(16), pady=px(14))
        self.lbl(vi, "Видео", FN.bold).pack(anchor="w")
        self.pv_w, self.pv_h = px(300), px(300)
        self.pv = tk.Canvas(vi, width=self.pv_w, height=self.pv_h, bg="#0E0E10", highlightthickness=0, cursor="hand2")
        self.pv.pack(pady=(px(8), px(8)))
        self.pv.bind("<Button-1>", lambda e: self.open_last())
        self._pv_empty()
        self.st = self.lbl(vi, "Опишите видео в чате — оно появится здесь.", FN.small, C["MUTED"],
                           wraplength=px(320), justify="left")
        self.st.pack(anchor="w")
        self.pb = tk.Canvas(vi, height=px(6), bg=C["FIELD"], highlightthickness=0)
        self.pb.pack(fill="x", pady=(px(8), px(10)))
        self._pb_k = 0.0
        row = tk.Frame(vi, bg=C["CARD"])
        row.pack(fill="x")
        self.RBtn(row, "Смотреть", self.open_last, variant="primary", height=34, pad=14).pack(side="left")
        self.RBtn(row, "Папка", self.open_folder, variant="secondary", height=34, pad=12).pack(side="left", padx=(px(8), 0))
        self.stop_btn = self.RBtn(row, "Стоп", self.stop, variant="secondary", height=34, pad=12)
        self.stop_btn.pack(side="left", padx=(px(8), 0))
        self.RBtn(row, "Код", self.show_code, variant="ghost", height=34, pad=10).pack(side="right")

        lc = tk.Frame(right, bg=C["CARD"], highlightthickness=1, highlightbackground=C["BORDER"])
        lc.grid(row=1, column=0, sticky="nsew", pady=(px(14), 0))
        li = tk.Frame(lc, bg=C["CARD"])
        li.pack(fill="both", expand=True, padx=px(16), pady=px(14))
        self.lbl(li, "Готовые видео", FN.bold).pack(anchor="w")
        self.lbl(li, "Двойной щелчок — открыть", FN.small, C["MUTED"]).pack(anchor="w", pady=(0, px(6)))
        self.lst = tk.Listbox(li, bg=C["FIELD"], fg=C["TEXT"], bd=0, highlightthickness=0, font=FN.small,
                              selectbackground=C["ACCENT_BG"], selectforeground=C["GOLD_TXT"], activestyle="none")
        self.lst.pack(fill="both", expand=True)
        self.lst.bind("<Double-Button-1>", lambda e: self._open_sel())
        self._renders = []

    def _tags(self):
        px, FN, C = self.px, self.FN, self.C
        t = self.chat
        t.tag_configure("who_me", foreground=C["GOLD_TXT"], font=FN.small_b, lmargin1=px(150), lmargin2=px(150),
                        spacing1=px(14), justify="left")
        t.tag_configure("me", background="#26231A", lmargin1=px(150), lmargin2=px(150), rmargin=px(8),
                        spacing1=px(3), spacing3=px(3))
        t.tag_configure("who_ai", foreground=C["ACCENT"], font=FN.small_b, spacing1=px(16))
        t.tag_configure("ai", lmargin1=px(2), lmargin2=px(2), rmargin=px(60))
        t.tag_configure("h", font=FN.h3 or FN.bold, spacing1=px(8), spacing3=px(2))
        t.tag_configure("b", font=FN.bold)
        t.tag_configure("li", lmargin1=px(14), lmargin2=px(30))
        t.tag_configure("code", font=FN.mono, background="#141417", foreground="#D8D8DE", lmargin1=px(12),
                        lmargin2=px(12), rmargin=px(60))
        t.tag_configure("ic", font=FN.mono, background="#232328", foreground="#F5D77E")
        t.tag_configure("sys", foreground=C["MUTED"], font=FN.small, spacing1=px(6), lmargin1=px(2), lmargin2=px(2))
        t.tag_configure("err", foreground=C["BAD"], font=FN.small, spacing1=px(6))
        t.tag_configure("ok", foreground=C["GOOD"], font=FN.small_b, spacing1=px(6))
        t.tag_configure("ph", foreground=C["ACCENT"], font=FN.small_b, spacing1=px(4), spacing3=px(4))

    def _placeholder(self, on):
        C = self.C
        txt = "Напишите сообщение… (Enter — отправить, Shift+Enter — новая строка)"
        cur = self.inp.get("1.0", "end-1c")
        if on and not cur.strip():
            self.inp.delete("1.0", "end")
            self.inp.insert("1.0", txt)
            self.inp.configure(fg=C["DIM"])
            self._ph = True
        elif not on and self._ph:
            self.inp.delete("1.0", "end")
            self.inp.configure(fg=C["TEXT"])
            self._ph = False

    def _on_enter(self, e):
        if e.state & 0x0001:      # Shift
            return None
        self.send()
        return "break"

    # ================================================================ вывод в чат
    def _w(self, fn):
        self.chat.configure(state="normal")
        try:
            fn()
        finally:
            self.chat.configure(state="disabled")
            self.chat.see("end")

    def add_sys(self, text, tag="sys"):
        if self.busy_ai:                  # пока ИИ пишет ответ, заметки ждут (иначе их сотрёт перерисовка ответа)
            self._later.append((text, tag))
            return
        self._w(lambda: self.chat.insert("end", "\n" + text, tag))

    def _flush_sys(self):
        later, self._later = self._later, []
        for text, tag in later:
            self.add_sys(text, tag)

    def add_me(self, text, thumbs=()):
        def go():
            self.chat.insert("end", "\nВы\n", "who_me")
            for im in thumbs:
                self.chat.image_create("end", image=im, padx=self.px(2), pady=self.px(4))
            if thumbs:
                self.chat.insert("end", "\n", "me")
            if text:
                self.chat.insert("end", text.strip() + "\n", "me")
        self._w(go)

    def _ai_begin(self):
        def go():
            self.chat.insert("end", "\nAI-сценарист\n", "who_ai")
            self.chat.mark_set("ai_start", "end-1c")
            self.chat.mark_gravity("ai_start", "left")
            self.chat.insert("end", "думаю…", ("ai", "sys"))
        self._w(go)

    def _ai_paint(self, text, final=False):
        def go():
            self.chat.delete("ai_start", "end")
            self._md(text, final)
            self.chat.insert("end", "\n")
        self._w(go)

    def _md(self, text, final):
        """Простой markdown: заголовки, списки, **жирный**, `код`, блоки кода. Код видео сворачивается в плашку."""
        t = self.chat
        parts = re.split(r"(```[^\n]*\n.*?```|```[^\n]*\n.*$)", text, flags=re.S)
        for part in parts:
            if not part:
                continue
            if part.startswith("```"):
                head = part.split("\n", 1)[0][3:].strip().lower()
                body = part.split("\n", 1)[1] if "\n" in part else ""
                closed = part.rstrip().endswith("```") and len(part.strip()) > 6
                body = body[:-3] if closed and body.endswith("```") else body
                if head == "nbsvideo" or "def frame" in body:
                    n = body.count("\n") + 1
                    if final and closed:
                        self._code_card(body)
                    else:
                        t.insert("end", "\n✍  Пишу код видео… %d строк\n" % n, "ph")
                else:
                    t.insert("end", "\n" + body.rstrip("\n") + "\n", ("ai", "code"))
                continue
            for line in part.split("\n"):
                m = re.match(r"^(#{1,4})\s+(.*)$", line)
                if m:
                    self._inline(m.group(2), ("ai", "h"))
                    t.insert("end", "\n", "ai")
                    continue
                m = re.match(r"^\s*([-*•]|\d+[.)])\s+(.*)$", line)
                if m:
                    bullet = "•" if not m.group(1)[0].isdigit() else m.group(1)
                    t.insert("end", bullet + "  ", ("ai", "li"))
                    self._inline(m.group(2), ("ai", "li"))
                    t.insert("end", "\n", ("ai", "li"))
                    continue
                self._inline(line, ("ai",))
                t.insert("end", "\n", "ai")

    def _inline(self, s, base):
        for tok in re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", s):
            if not tok:
                continue
            if tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
                self.chat.insert("end", tok[2:-2], base + ("b",))
            elif tok.startswith("`") and tok.endswith("`") and len(tok) > 2:
                self.chat.insert("end", tok[1:-1], base + ("ic",))
            else:
                self.chat.insert("end", tok, base)

    def _code_card(self, code):
        C, px, FN = self.C, self.px, self.FN
        f = tk.Frame(self.chat, bg="#1A1A1E", highlightthickness=1, highlightbackground=C["ACCENT_D"])
        n = code.count("\n") + 1
        if self._chars_active():
            tk.Label(f, text="🧍  Персонажи кодом · %d строк" % n, bg="#1A1A1E", fg=C["GOLD_TXT"], font=FN.small_b).pack(
                side="left", padx=(px(12), px(10)), pady=px(8))
            self.RBtn(f, "Код", lambda c=code: self.show_code(c), variant="secondary", height=30, pad=10,
                      font=FN.small_b).pack(side="left", padx=(0, px(10)), pady=px(6))
            self.chat.insert("end", "\n")
            self.chat.window_create("end", window=f, padx=px(2), pady=px(4))
            self.chat.insert("end", "\n")
            return
        tk.Label(f, text="🎬  Код видео готов · %d строк" % n, bg="#1A1A1E", fg=C["GOLD_TXT"], font=FN.small_b).pack(
            side="left", padx=(px(12), px(10)), pady=px(8))
        self.RBtn(f, "Собрать видео", lambda c=code: self.start_video(c, fresh=True), variant="primary", height=30,
                  pad=12, font=FN.small_b).pack(side="left", padx=(0, px(6)), pady=px(6))
        self.RBtn(f, "Код", lambda c=code: self.show_code(c), variant="secondary", height=30, pad=10,
                  font=FN.small_b).pack(side="left", padx=(0, px(10)), pady=px(6))
        self.chat.insert("end", "\n")
        self.chat.window_create("end", window=f, padx=px(2), pady=px(4))
        self.chat.insert("end", "\n")

    def _thumb(self, path, h=None):
        if not ImageTk:
            return None
        try:
            im = Image.open(path)
            h = h or self.px(110)
            im.thumbnail((h * 3, h))
            ph = ImageTk.PhotoImage(im)
            self._imgs.append(ph)
            return ph
        except Exception:
            return None

    def add_image(self, path, h=None, tag="sys"):
        ph = self._thumb(path, h)
        if ph:
            self._w(lambda: (self.chat.insert("end", "\n", tag), self.chat.image_create("end", image=ph, pady=self.px(4))))

    def add_video_card(self, res):
        C, px, FN = self.C, self.px, self.FN
        f = tk.Frame(self.chat, bg="#17241B", highlightthickness=1, highlightbackground=C["GOOD"])
        ph = self._thumb(res.get("thumb"), px(90))
        if ph:
            tk.Label(f, image=ph, bg="#17241B").pack(side="left", padx=px(8), pady=px(8))
        col = tk.Frame(f, bg="#17241B")
        col.pack(side="left", padx=(px(4), px(12)), pady=px(8))
        tk.Label(col, text="Видео готово", bg="#17241B", fg=C["GOOD"], font=FN.bold).pack(anchor="w")
        tk.Label(col, text="%s×%s · %.1f с · собрано за %s с" % (res.get("W"), res.get("H"), res.get("duration", 0),
                                                              res.get("secs")),
                 bg="#17241B", fg=C["MUTED"], font=FN.small).pack(anchor="w")
        r = tk.Frame(col, bg="#17241B")
        r.pack(anchor="w", pady=(px(6), 0))
        self.RBtn(r, "Смотреть", lambda: _open_path(res["video"]), variant="primary", height=30, pad=12,
                  font=FN.small_b).pack(side="left")
        self.RBtn(r, "Папка", lambda: _open_path(Path(res["video"]).parent), variant="secondary", height=30, pad=10,
                  font=FN.small_b).pack(side="left", padx=(px(6), 0))
        self._w(lambda: (self.chat.insert("end", "\n"), self.chat.window_create("end", window=f, pady=px(6)),
                         self.chat.insert("end", "\n")))

    # ================================================================ вложения
    def pick_files(self):
        fs = filedialog.askopenfilenames(title="Видео, фото или звук",
                                         filetypes=[("Видео, фото, звук", " ".join("*" + e for e in VIDEO_EXT + IMAGE_EXT + AUDIO_EXT)),
                                                    ("Все файлы", "*.*")])
        for f in fs or ():
            self.add_attachment(f)

    def add_attachment(self, path):
        p = Path(path)
        ext = p.suffix.lower()
        if ext not in VIDEO_EXT + IMAGE_EXT + AUDIO_EXT:
            return messagebox.showinfo("Файл", "Можно прикрепить видео (%s), фото (%s) или звук (%s)." % (
                ", ".join(VIDEO_EXT), ", ".join(IMAGE_EXT), ", ".join(AUDIO_EXT)))
        kind = "video" if ext in VIDEO_EXT else "audio" if ext in AUDIO_EXT else "image"
        a = {"path": str(p), "name": p.name, "kind": kind, "ready": False,
             "frames": [], "note": "", "id": len(self.attach) + 1}
        self.attach.append(a)
        self._chips()
        okey = ""
        try:
            okey = self.app.okey.get().strip()
        except Exception:
            pass
        threading.Thread(target=self._prep, args=(a, okey, bool(self.deep.get())), daemon=True).start()

    def _chips(self):
        C, px, FN = self.C, self.px, self.FN
        for w in self.chips.winfo_children():
            w.destroy()
        for a in self.attach:
            f = tk.Frame(self.chips, bg="#2A2A31")
            f.pack(side="left", padx=(0, px(6)))
            ic = {"video": "🎞", "audio": "🎵"}.get(a["kind"], "🖼")
            st = "" if a["ready"] else "  · " + (a.get("stage") or "готовлю…")
            if a.get("err"):
                st = "  · " + a["err"][:40]
            tk.Label(f, text="%s %s%s" % (ic, a["name"][:28], st), bg="#2A2A31", fg=C["TEXT"], font=FN.small).pack(
                side="left", padx=(px(8), px(4)), pady=px(4))
            x = tk.Label(f, text="✕", bg="#2A2A31", fg=C["MUTED"], font=FN.small_b, cursor="hand2")
            x.pack(side="left", padx=(0, px(8)))
            x.bind("<Button-1>", lambda e, a=a: (self.attach.remove(a), self._chips()))

    def _prep(self, a, okey, deep=False):
        """Кадры (и расшифровка) из видео; уменьшенная копия фото. Работает в фоне."""
        try:
            d = self.root / "attach" / ("%d_%s" % (int(time.time() * 1000), re.sub(r"[^\w.-]+", "_", a["name"])[:40]))
            d.mkdir(parents=True, exist_ok=True)
            if a["kind"] == "audio":
                info = self._probe(a["path"])
                dur = info.get("dur") or 0
                a["note"] = "Звук «%s»: %.1f с." % (a["name"], dur)
                a["audio"] = {"path": a["path"], "segments": []}
                if okey:
                    segs = self._transcribe(a["path"], d, okey, dur, segments=True)
                    if segs:
                        a["audio"]["segments"] = segs
                        a["note"] += " Расшифровка по фразам (секунды): " + " ".join("[%.1f–%.1f] %s" % (x, y, z) for x, y, z in segs)[:6000]
                else:
                    a["note"] += " (Без ключа OpenAI речь не расшифрована: если это озвучка — спроси у меня текст или ставь субтитры по смыслу.)"
            elif a["kind"] == "image":
                im = Image.open(a["path"]).convert("RGB")
                im.thumbnail((1280, 1280))
                out = d / "img.jpg"
                im.save(out, quality=88)
                a["frames"] = [str(out)]
                a["note"] = "Фото «%s», %d×%d." % (a["name"], im.width, im.height)
            else:
                info = self._probe(a["path"])
                dur = info.get("dur") or 0
                n = 8 if dur >= 2 else 4
                for i in range(n):
                    tt = (i + 0.5) / n * dur if dur else i
                    out = d / ("f%02d.jpg" % (i + 1))
                    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "%.2f" % tt, "-i", a["path"], "-frames:v", "1",
                                        "-vf", "scale='min(640,iw)':-2", "-q:v", "4", str(out)],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WIN)
                    if out.exists():
                        a["frames"].append(str(out))
                        a.setdefault("times", []).append(round(tt, 1))
                if not a["frames"]:
                    raise RuntimeError("не удалось взять кадры (FFmpeg)")
                a["note"] = ("Видео «%s»: %.1f с, %s×%s, %s к/с, звук: %s. Ниже %d кадров по порядку, время: %s с."
                             % (a["name"], dur, info.get("w", "?"), info.get("h", "?"), info.get("fps", "?"),
                                "есть" if info.get("audio") else "нет", len(a["frames"]),
                                ", ".join(str(x) for x in a.get("times", []))))
                a["clip"] = a["path"]
                if info.get("audio"):
                    a["audio"] = {"path": a["path"], "segments": []}
                if info.get("audio") and okey:
                    segs = self._transcribe(a["path"], d, okey, dur, segments=True)
                    if segs:
                        a["audio"]["segments"] = segs
                        a["note"] += "\nРасшифровка речи из видео по фразам (секунды): " + " ".join(
                            "[%.1f–%.1f] %s" % (x, y, z) for x, y, z in segs)[:6000]
                elif info.get("audio"):
                    a["note"] += "\n(Речь не расшифрована: нет ключа OpenAI. Голос и музыку подбери по смыслу.)"
                if deep and ai_study is not None:
                    self._study(a, d)
            a["ready"] = True
        except Exception as e:
            a["err"] = str(e)[:120]
            a["ready"] = True
        self.q.put(("chips",))

    def _study(self, a, d):
        """Полный разбор ролика: каждый кадр, склейки, цвета, движение, звук + листы кадров для ИИ."""
        def log(m):
            a["stage"] = m.replace("Разбор: ", "")[:46]
            self.q.put(("chips",))
        try:
            log("изучаю каждый кадр…")
            st = ai_study.study(a["path"], d / "study", log)
            st["segments"] = (a.get("audio") or {}).get("segments") or []
            st["name"], st["path"] = a["name"], a["path"]
            a["study"] = st
            a["note"] += ("\nПрограмма изучила все %d кадров: %d сцен (склеек), темп звука %s."
                          % (st["frames_scanned"], len(st["shots"]), (st.get("audio") or {}).get("bpm") or "—"))
        except Exception as e:
            a["note"] += "\n(Полный разбор не получился: %s — работаю по %d кадрам.)" % (str(e)[:120], len(a["frames"]))
        a["stage"] = ""

    def _probe(self, path):
        out = {}
        try:
            r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate:format=duration",
                                "-of", "json", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WIN)
            j = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
            out["dur"] = float(j.get("format", {}).get("duration") or 0)
            for s in j.get("streams", []):
                if s.get("codec_type") == "video" and "w" not in out:
                    out["w"], out["h"] = s.get("width"), s.get("height")
                    try:
                        a, b = s.get("r_frame_rate", "0/1").split("/")
                        out["fps"] = round(float(a) / float(b or 1))
                    except Exception:
                        pass
                if s.get("codec_type") == "audio":
                    out["audio"] = True
        except Exception:
            pass
        return out

    def _transcribe(self, path, d, okey, dur, segments=False):
        try:
            mp3 = d / "speech.mp3"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", path, "-t", "600", "-vn", "-ac", "1", "-ar", "16000",
                            "-b:a", "48k", str(mp3)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WIN)
            if not mp3.exists() or mp3.stat().st_size < 2000:
                return ""
            OpenAI = self.G.get("OpenAI")
            cl = OpenAI(api_key=okey)
            with open(mp3, "rb") as fh:
                if segments:
                    r = cl.audio.transcriptions.create(model="whisper-1", file=fh, response_format="verbose_json")
                else:
                    r = cl.audio.transcriptions.create(model="whisper-1", file=fh)
            try:
                self.G["spend"](min(dur, 600) / 60 * 0.006, "расшифровка")
            except Exception:
                pass
            if segments:
                segs = getattr(r, "segments", None) or (r.get("segments") if isinstance(r, dict) else None) or []
                out = []
                for sg in segs:
                    g = sg if isinstance(sg, dict) else sg.__dict__
                    out.append((round(float(g.get("start", 0)), 2), round(float(g.get("end", 0)), 2), str(g.get("text", "")).strip()))
                return out
            return (getattr(r, "text", "") or "").strip()
        except Exception:
            return [] if segments else ""

    # ================================================================ отправка и ответ ИИ
    def _key(self):
        try:
            return self.app.akey.get().strip()
        except Exception:
            return ""

    def send(self):
        if self.busy_ai:
            return
        text = "" if self._ph else self.inp.get("1.0", "end").strip()
        if not text and not self.attach:
            return
        if any(not a["ready"] for a in self.attach):
            return messagebox.showinfo("Подождите", "Вложение ещё готовится (берутся кадры из видео)…")
        if not self._key() and not self.site.get():
            messagebox.showerror("Ключ", "Вставьте ключ Anthropic (Claude) в окне «Ключи API» "
                                 "или включите «Через сайт Claude (моя подписка, без API)».")
            try:
                self.app.show_settings()
            except Exception:
                pass
            return
        thumbs, blocks, names, studies = [], [], [], []
        for a in self.attach:
            if a.get("err"):
                continue
            if a.get("study"):
                studies.append(a)
            extra = []
            if a.get("audio"):
                nm = ("aud%d" if a["kind"] == "audio" else "vaud%d") % (1 + len([n for n in self.audio_files if n.startswith("aud" if a["kind"] == "audio" else "vaud")]))
                self.audio_files[nm] = a["audio"]
                extra.append("звук «%s»" % nm)
            if a.get("clip"):
                nm = "vid%d" % (1 + len([n for n in self.clips if n.startswith("vid")]))
                self.clips[nm] = a["clip"]
                extra.append("само видео «%s» (c.video)" % nm)
            blocks.append({"type": "text", "text": a["note"] + (" В коде доступно: %s." % ", ".join(extra) if extra else "")})
            if a["kind"] == "audio":
                continue
            if a.get("study"):
                strip = self._strip([f["path"] for f in a["study"]["frames"][:: max(1, len(a["study"]["frames"]) // 6)][:6]])
                if strip:
                    thumbs.append(strip)
                continue
            k0 = len([n for n in self.images if n.startswith("ref" if a["kind"] == "video" else "img")])
            for i, fp in enumerate(a["frames"]):
                blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                           "data": base64.b64encode(Path(fp).read_bytes()).decode()}})
                nm = ("ref%d" if a["kind"] == "video" else "img%d") % (k0 + i + 1)
                self.images[nm] = fp
                names.append(nm)
            strip = self._strip(a["frames"][:6])
            if strip:
                thumbs.append(strip)
        if names:
            blocks.append({"type": "text", "text": "(Эти картинки доступны в коде видео как c.image(\"%s\") … — "
                                                   "используй их, только если я прошу взять мою картинку.)" % "\", \"".join(names)})
        vo = getattr(self, "vo", None)
        if vo and vo.get("stage") == "lang" and text and not self.attach:
            self.inp.delete("1.0", "end")
            self.add_me(text)
            return self._vo_lang(text, typed=True)
        if vo and vo.get("stage") == "wait_audio":
            au = [a for a in self.attach if a["kind"] == "audio" and not a.get("err") and a.get("audio")]
            if au:
                a = au[0]
                nm = next((k for k, v in self.audio_files.items() if v is a["audio"]), None) or \
                    "aud%d" % (1 + len([n for n in self.audio_files if n.startswith("aud")]))
                self.audio_files[nm] = a["audio"]
                self.inp.delete("1.0", "end")
                self.attach = []
                self._chips()
                return self._vo_audio(a, nm, text)
        name, W, H = self._format()
        fps = int(self.fps.get() or 30)
        req = (text or "Сделай такое же видео.") + "\n\n[Формат видео в программе: %d×%d, %d к/с]" % (W, H, fps)
        if self.chars and self.chars.get("stage") == "show" and not studies and text:
            self._chars_lock()
            self.chars.update(stage="make", qa=0, fixes=0)
            req = (text + "\n\n(Это правка ПЕРСОНАЖЕЙ, шаг 1: пришли исправленный лист персонажей ЦЕЛИКОМ одним блоком "
                   "```nbsvideo```. Если я прошу сразу собрать видео — ответь ШАГ 2 полным кодом ролика.)")
            if re.search(r"собер|собир|делай видео|жаса|нравится|ок\b|ok\b|давай", text.lower()) and len(text) < 40:
                self.inp.delete("1.0", "end")
                self.chars["stage"] = "show"
                return self.chars_ok()
        if studies and self.site.get():
            for a in studies:
                fr = a["study"]["frames"]
                for f in fr[:: max(1, len(fr) // 8)][:8]:
                    blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                               "data": base64.b64encode(Path(f["path"]).read_bytes()).decode()}})
            self.add_sys("Полный покадровый разбор работает только по API-ключу. В режиме сайта отправляю 8 кадров ролика картинками.")
            studies = []
        if studies:
            self.add_me(text or "Сделай такое же видео.", thumbs)
            self.inp.delete("1.0", "end")
            self.attach = []
            self._chips()
            self.flow = None
            if self.proc is None and not self._full_running:
                self._busy_render = False     # прошлая проверка кадров брошена — новая сборка разрешена
            return self._deep_start(studies, blocks, req)
        blocks.append({"type": "text", "text": req})
        self.msgs.append({"role": "user", "content": blocks})
        self.add_me(text or "Сделай такое же видео.", thumbs)
        self.inp.delete("1.0", "end")
        self.attach = []
        self._chips()
        self.flow = None
        if self.proc is None and not self._full_running:
            self._busy_render = False     # прошлая проверка кадров брошена — новая сборка разрешена
        self._ask()

    # ================================================================ полный разбор ролика
    def _deep_start(self, studies, blocks, req):
        nb = sum((len(a["study"]["sheets"]) + 5) // 6 for a in studies)
        nsh = sum(len(a["study"]["sheets"]) for a in studies)
        self.add_sys("Полный разбор: ИИ смотрит листы кадров — %d шт. (запросов: %d%s), примерно $%.2f. Потом пишет код как оригинал."
                     % (nsh, nb, "", nb * 0.09 + 0.05))
        self.busy_ai = True
        self.send_btn.configure(state="disabled")
        self._stream = ""
        self._ai_begin()
        threading.Thread(target=self._deep_worker, args=(self._key(), studies, blocks, req), daemon=True).start()

    @staticmethod
    def _range_text(st, t0, t1):
        L = ["Ролик: %.2f с, %sx%s. Этот отрезок: %.1f–%.1f с." % (st["dur"], st["info"].get("w"), st["info"].get("h"), t0, t1)]
        for s in st["shots"]:
            if s["t1"] >= t0 - 0.01 and s["t0"] <= t1 + 0.01:
                L.append("Сцена %d: %.2f–%.2f с, движение %s, яркость %s, цвета %s" % (
                    s["n"], s["t0"], s["t1"], s.get("motion"), s.get("bright"), " ".join(s.get("colors", [])[:5])))
        au = st.get("audio") or {}
        if au.get("bpm"):
            L.append("Темп звука ~%s BPM." % au["bpm"])
        hits = [h for h in au.get("hits") or [] if t0 - 0.5 <= h <= t1 + 0.5]
        if hits:
            L.append("Удары звука (с): " + ", ".join(str(h) for h in hits[:40]))
        segs = [x for x in st.get("segments") or [] if x[1] >= t0 - 0.5 and x[0] <= t1 + 0.5]
        if segs:
            L.append("Речь (с): " + " ".join("[%.1f–%.1f] %s" % (a, b, t) for a, b, t in segs)[:5000])
        return "\n".join(L)

    def _deep_worker(self, key, studies, blocks, req):
        anthropic = self.G.get("anthropic")
        model = self.G.get("CLAUDE_MODEL") or "claude-sonnet-5-5"
        cin, cout = (self.G.get("CLAUDE_IN_PER_TOKEN") or 3e-6), (self.G.get("CLAUDE_OUT_PER_TOKEN") or 15e-6)
        shown = "### Разбор ролика\n"
        try:
            client = anthropic.Anthropic(api_key=key)
            result = []
            total = sum((len(a["study"]["sheets"]) + 5) // 6 for a in studies)
            done = 0
            for a in studies:
                st = a["study"]
                sheets = st["sheets"]
                batches = [sheets[i:i + 6] for i in range(0, len(sheets), 6)]
                parts = []
                shown += "\n**%s** — %.1f с, %d сцен, изучено кадров: %d\n" % (st["name"], st["dur"], len(st["shots"]), st["frames_scanned"])
                for bi, b in enumerate(batches):
                    done += 1
                    t0 = 0.0 if bi == 0 else b[0]["t0"]
                    t1 = st["dur"] if bi == len(batches) - 1 else batches[bi + 1][0]["t0"]
                    self.q.put(("status", "ИИ изучает ролик: часть %d из %d…" % (done, total), 0.02 * done / max(1, total)))
                    task = ("Отрезок %.1f–%.1f с ролика «%s» (часть %d из %d). " % (t0, t1, st["name"], bi + 1, len(batches)) +
                            ("Сначала дай блок «ОБЩИЙ СТИЛЬ» (4–6 строк: жанр, формат, шрифты, палитра hex, приём хука, "
                             "персонажи, монтаж), затем сцены. " if bi == 0 else "Только сцены этого отрезка. ") +
                            "\n\n" + self._range_text(st, t0, t1))
                    content = [{"type": "text", "text": task}]
                    for sh in b:
                        content.append({"type": "text", "text": "Лист кадров t=%.1f–%.1f с:" % (sh["t0"], sh["t1"])})
                        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                                    "data": base64.b64encode(Path(sh["path"]).read_bytes()).decode()}})
                    kw = dict(model=model, max_tokens=12000, system=ANALYST, messages=[{"role": "user", "content": content}])
                    txt = ""
                    if hasattr(client.messages, "stream"):
                        with client.messages.stream(**kw) as s_:
                            for dl in s_.text_stream:
                                txt += dl
                                self.q.put(("delta", shown + txt))
                            fm = s_.get_final_message()
                    else:
                        fm = client.messages.create(**kw)
                        txt = "".join(getattr(x, "text", "") for x in fm.content if getattr(x, "type", "") == "text")
                    self._spend(getattr(fm, "usage", None), cin, cout)
                    parts.append(txt.strip())
                    shown += txt.strip() + "\n"
                    self.q.put(("delta", shown))
                bd = "\n\n".join(parts)
                try:
                    (Path(st["sheets"][0]["path"]).parent / "razbor.md").write_text(bd, encoding="utf-8")
                except Exception:
                    pass
                result.append((a, bd))
            self.q.put(("deep_ready", shown, blocks, result, req))
        except Exception as e:
            self.q.put(("deep_fail", "%s: %s" % (type(e).__name__, str(e)[:300]), shown, blocks, studies, req))

    def _keyframes(self, st, n=20):
        """По одному кадру на сцену (не больше n) — чтобы ИИ видел оригинал рядом с разбором."""
        fr = [f for f in st["frames"] if f.get("shot")] or st["frames"]
        if len(fr) > n:
            k = len(fr) / n
            fr = [fr[int(i * k)] for i in range(n)]
        return fr

    def _ev_deep_ready(self, shown, blocks, result, req):
        self.busy_ai = False
        self.send_btn.configure(state="normal")
        self._ai_paint(shown, final=True)
        self._flush_sys()
        content = list(blocks)
        for a, bd in result:
            st = a["study"]
            content.append({"type": "text", "text": "«РАЗБОР РОЛИКА» «%s»\n%s\n\nПОКАДРОВЫЙ РАЗБОР ПО СЦЕНАМ:\n%s"
                            % (st["name"], ai_study.summary_text(st, st.get("segments")), bd)})
            k0 = len([n for n in self.images if n.startswith("ref")])
            names = []
            for i, f in enumerate(self._keyframes(st)):
                nm = "ref%d" % (k0 + i + 1)
                self.images[nm] = f["path"]
                names.append(nm)
                content.append({"type": "text", "text": "Кадр оригинала t=%.2f с%s:" % (f["t"], (" (сцена %d)" % f["shot"]) if f.get("shot") else "")})
                content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                            "data": base64.b64encode(Path(f["path"]).read_bytes()).decode()}})
            content.append({"type": "text", "text": "(Кадры доступны в коде как c.image(\"%s\") … — бери их, только если я прошу "
                                                    "взять мои кадры.)" % "\", \"".join(names[:3])})
            self.ref = {"path": st["path"], "dur": st["dur"], "shots": st["shots"], "name": st["name"],
                        "keys": [f["path"] for f in self._keyframes(st, 4)]}
        content.append({"type": "text", "text": req + "\n(Есть «РАЗБОР РОЛИКА» — повтори ролик как оригинал по правилам, "
                                                     "если я не попросил другое.)\n\n" + CHAR_STEP})
        self.msgs.append({"role": "user", "content": content})
        self.chars = {"stage": "make", "fixes": 0, "qa": 0, "code": None, "img": None}
        self._save_chat()
        self.add_sys("Шаг 1 из 3: ИИ рисует кодом персонажей ролика — вы их утвердите, потом текст озвучки и видео.")
        self._ask()

    # ================================================================ шаг «персонажи»
    def _chars_active(self):
        ch = self.chars
        return bool(ch and ch.get("stage") in ("make", "render", "qa"))

    def _chars_done(self, text, code):
        """Ответ ИИ на шаге «персонажи». True — ответ обработан здесь."""
        ch = self.chars
        if not ch or ch.get("stage") not in ("make", "qa"):
            return False
        if not code and "БЕЗ-ПЕРСОНАЖЕЙ" in text.upper().replace(" ", "-"):
            self.chars = None
            self.add_sys("В ролике нет персонажей — переходим к озвучке.")
            self.vo = {"stage": "lang", "chars": ""}
            self._vo_ask_lang()
            return True
        if ch["stage"] == "qa" and not code:
            self._show_chars()
            return True
        if not code:
            self.add_sys("ИИ ответил текстом без кода персонажей. Напишите, что изменить, или «нарисуй персонажей».")
            return True                  # обычный ответ текстом — ждём, что скажет пользователь
        if ch["stage"] == "qa":
            self.add_sys("ИИ поправил персонажей — рисую снова…")
        ch["code"], ch["stage"] = code, "render"
        self.code = code
        self._ev_status("Рисую персонажей…", 0.03)
        threading.Thread(target=self._chars_worker, args=(code,), daemon=True).start()
        return True

    def _chars_worker(self, code):
        try:
            d = self._new_job_dir()
            (d / "scene.py").write_text(code, encoding="utf-8")
            job = self._job(d, "preview")
            job["times"] = [0.3, 1.0, 1.6]
            res = self._run_worker(job)
        except Exception as e:
            res = {"ok": False, "stage": "engine", "error": "%s: %s" % (type(e).__name__, e)}
        self.q.put(("chars_shot", res))

    def _ev_chars_shot(self, res):
        ch = self.chars
        if not ch:
            return
        if res.get("stopped"):
            ch["stage"] = "make"
            return self._ev_status("Остановлено.", 0.0)
        if not res.get("ok"):
            ch["fixes"] += 1
            err = res.get("error", "?")
            if ch["fixes"] > MAX_FIX:
                ch["stage"] = "make"
                self.add_sys("Персонажи не нарисовались: %s. Напишите «переделай персонажей» или опишите их." % err[:200], "err")
                return self._ev_status("Ошибка в коде персонажей.", 0.0, self.C["BAD"])
            self.add_sys("Ошибка в коде персонажей: %s — ИИ исправляет (попытка %d из %d)…" % (err[:200], ch["fixes"], MAX_FIX), "err")
            ch["stage"] = "make"
            self.msgs.append({"role": "user", "content": [{"type": "text", "text":
                              "Код листа персонажей не запустился. Ошибка: %s\nИсправь и пришли ПОЛНЫЙ код листа персонажей "
                              "одним блоком ```nbsvideo```. Коротко." % err}]})
            return self._ask()
        ch["img"] = res["preview"]
        self._pv_show(res["preview"])
        if self.qa.get() and ch["qa"] < 1:
            ch["qa"] += 1
            ch["stage"] = "qa"
            self._ev_status("ИИ сверяет персонажей с рисовкой ролика…", 0.05)
            blk = [{"type": "text", "text": "Твой лист персонажей (моменты 0.3, 1.0, 1.6 с):"},
                   {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                "data": base64.b64encode(Path(res["preview"]).read_bytes()).decode()}}]
            keys = (self.ref or {}).get("keys") or []
            if keys:
                blk.append({"type": "text", "text": "Кадры оригинала для сравнения рисовки:"})
                for k in keys[:4]:
                    blk.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                            "data": base64.b64encode(Path(k).read_bytes()).decode()}})
            blk.append({"type": "text", "text":
                        "Это твой лист персонажей. Сравни с рисовкой оригинала: пропорции, обводка, цвета, одежда, глаза и рот. "
                        "Проверь дефекты: части тела отдельно от тела, кривое лицо, рот не на месте, персонаж за краем или на "
                        "другом, подпись налезает. Если похоже и без дефектов — ответь ровно одной строкой: ГОТОВО-OK. Иначе — "
                        "1–2 строки, что исправил, и ПОЛНЫЙ код листа персонажей одним блоком ```nbsvideo```."})
            self.msgs.append({"role": "user", "content": blk})
            return self._ask()
        self._show_chars()

    def _show_chars(self):
        ch = self.chars
        ch["stage"] = "show"
        for b in self._char_btns:
            try:
                b.configure(state="disabled")
            except Exception:
                pass
        C, px, FN = self.C, self.px, self.FN
        self.add_sys("Персонажи готовы. Нравятся?", "ok")
        self.add_image(ch["img"], px(280))

        def go():
            f = tk.Frame(self.chat, bg="#1A1A1E", highlightthickness=1, highlightbackground=C["ACCENT_D"])
            b1 = self.RBtn(f, "Нравится — дальше", self.chars_ok, variant="primary", height=32, pad=14, font=FN.small_b)
            b1.pack(side="left", padx=(px(10), px(6)), pady=px(6))
            b2 = self.RBtn(f, "Другой вариант", self.chars_again, variant="secondary", height=32, pad=12, font=FN.small_b)
            b2.pack(side="left", padx=(0, px(10)), pady=px(6))
            tk.Label(f, text="или напишите, что изменить", bg="#1A1A1E", fg=C["MUTED"], font=FN.small).pack(
                side="left", padx=(0, px(12)))
            self._char_btns = [b1, b2]
            self.chat.insert("end", "\n")
            self.chat.window_create("end", window=f, padx=px(2), pady=px(4))
            self.chat.insert("end", "\n")
        self._w(go)
        self._ev_status("Утвердите персонажей: «Нравится — дальше».", 0.0, self.C["GOLD_TXT"])
        self._save_chat()

    def _chars_lock(self):
        for b in self._char_btns:
            try:
                b.configure(state="disabled")
            except Exception:
                pass
        self._char_btns = []

    def chars_ok(self):
        ch = self.chars
        if self.busy_ai or not ch or ch.get("stage") != "show":
            return
        self._chars_lock()
        self.add_me("Нравится — дальше")
        code = ch["code"]
        self.chars = None
        self.vo = {"stage": "lang", "chars": code}
        self._vo_ask_lang()

    # ================================================================ шаг «озвучка»: язык -> текст -> файл голоса -> видео
    def _btn_row(self, items, note=""):
        C, px, FN = self.C, self.px, self.FN
        self._vo_lock()

        def go():
            f = tk.Frame(self.chat, bg="#1A1A1E", highlightthickness=1, highlightbackground=C["ACCENT_D"])
            bs = []
            for i, (label, fn) in enumerate(items):
                b = self.RBtn(f, label, fn, variant="primary" if i == 0 else "secondary", height=32, pad=12, font=FN.small_b)
                b.pack(side="left", padx=(px(10) if i == 0 else 0, px(6)), pady=px(6))
                bs.append(b)
            if note:
                tk.Label(f, text=note, bg="#1A1A1E", fg=C["MUTED"], font=FN.small).pack(side="left", padx=(px(4), px(12)))
            self._vo_btns = bs
            self.chat.insert("end", "\n")
            self.chat.window_create("end", window=f, padx=px(2), pady=px(4))
            self.chat.insert("end", "\n")
        self._w(go)

    def _vo_lock(self):
        for b in getattr(self, "_vo_btns", []):
            try:
                b.configure(state="disabled")
            except Exception:
                pass
        self._vo_btns = []

    def _vo_ask_lang(self):
        self.add_sys("Шаг 2 из 3 — озвучка. На каком языке будет озвучка ролика?", "ok")
        self._btn_row([("Қазақша", lambda: self._vo_lang("казахский (қазақ тілі)")),
                       ("Русский", lambda: self._vo_lang("русский")),
                       ("English", lambda: self._vo_lang("английский (English)")),
                       ("Как в оригинале", lambda: self._vo_lang("как в оригинале")),
                       ("Без моей озвучки", self._vo_skip)], "или напишите язык")
        self._ev_status("Выберите язык озвучки.", 0.0, self.C["GOLD_TXT"])
        self._save_chat()

    def _vo_lang(self, lang, typed=False):
        vo = getattr(self, "vo", None)
        if self.busy_ai or not vo or vo.get("stage") not in ("lang",):
            return
        self._vo_lock()
        if not typed:
            self.add_me(lang.split(" (")[0].capitalize())
        vo.update(stage="script", lang=lang)
        self.msgs.append({"role": "user", "content": [{"type": "text", "text": VO_STEP.replace("{lang}", lang)}]})
        self.add_sys("ИИ пишет текст озвучки по разбору ролика…")
        self._ask()

    def _vo_skip(self):
        vo = getattr(self, "vo", None)
        if self.busy_ai or not vo:
            return
        self._vo_lock()
        self.add_me("Без моей озвучки — голоса программы")
        code = vo.get("chars")
        lines = vo.get("lines")
        self.vo = None
        extra = ""
        if lines:
            extra = (" Реплики возьми из утверждённого текста озвучки (VOICE с голосами программы на том же языке, в те же "
                     "секунды):\n" + "\n".join("[%.1f–%.1f] %s: %s" % (l["t0"], l["t1"], l["who"], l["text"]) for l in lines))
        self._step2("Персонажи утверждены ✅. ШАГ 3: пришли ПОЛНЫЙ код ролика как оригинал по «РАЗБОРУ РОЛИКА». "
                    "Функции персонажей ch_… вставь БЕЗ ИЗМЕНЕНИЙ (меняй только аргументы: позы, рот, взгляд, эмоции)."
                    + extra + "\nУтверждённый лист персонажей:\n```nbsvideo\n%s\n```" % (code or ""))

    @staticmethod
    def _vo_plain(lines, roles=False):
        if roles:
            return "\n".join("%s: %s" % (l["who"], l["text"]) for l in lines)
        return "\n".join(l["text"] for l in lines)

    def _vo_copy(self, roles=False):
        vo = getattr(self, "vo", None)
        if not vo or not vo.get("lines"):
            return
        txt = self._vo_plain(vo["lines"], roles)
        try:
            self.page.clipboard_clear()
            self.page.clipboard_append(txt)
            self.add_sys("Текст скопирован — вставьте его в ElevenLabs / Google AI Studio.", "ok")
        except Exception:
            pass

    def _vo_script_ready(self, text):
        """Ответ ИИ с текстом озвучки. True — обработан здесь."""
        vo = getattr(self, "vo", None)
        if not vo or vo.get("stage") not in ("script", "wait_audio"):
            return False
        lines = ai_align.parse_script(text)
        if len(lines) < 1:
            return vo["stage"] == "script"        # ИИ что-то спросил — ждём ответа пользователя
        vo.update(stage="wait_audio", lines=lines, script=text)
        whos = []
        for l in lines:
            if l["who"] not in whos:
                whos.append(l["who"])
        secs = sum(len(l["text"]) for l in lines) / 14.0
        self.add_sys("Шаг 3 из 3. Текст озвучки готов: %d реплик, голоса: %s, примерно %.0f с речи.\n"
                     "Озвучьте его (ElevenLabs, Google AI Studio…) ОДНИМ файлом по порядку реплик и прикрепите mp3/wav кнопкой 📎 — "
                     "программа сама привяжет каждую реплику к голосу, рты персонажей и субтитры пойдут по вашей озвучке, "
                     "и видео соберётся под неё. Нужно изменить текст — просто напишите." % (len(lines), ", ".join(whos), secs), "ok")
        items = [("Скопировать текст", lambda: self._vo_copy(False))]
        if len(whos) > 1:
            items.append(("Скопировать по ролям", lambda: self._vo_copy(True)))
        items.append(("Собрать без моей озвучки", self._vo_skip))
        self._btn_row(items, "потом 📎 прикрепите файл озвучки")
        self._ev_status("Прикрепите файл озвучки (📎) и нажмите «Отправить».", 0.0, self.C["GOLD_TXT"])
        self._save_chat()
        return True

    def _vo_audio(self, a, nm, text):
        """Пришёл файл озвучки: привязываем реплики к голосу и просим ИИ полный ролик под него."""
        vo = self.vo
        vo["stage"] = "align"
        self._vo_lock()
        self.add_me((text + "\n" if text else "") + "🎵 " + a["name"])
        self.busy_ai = True
        self.send_btn.configure(state="disabled")
        self._ev_status("Привязываю текст к вашей озвучке…", 0.02)

        def work():
            try:
                d = self.root / "attach" / ("align_%d" % int(time.time()))
                d.mkdir(parents=True, exist_ok=True)
                segs = ai_align.align(a["path"], [l["text"] for l in vo["lines"]], d)
                info = self._probe(a["path"])
                self.q.put(("vo_aligned", a, nm, text, segs, float(info.get("dur") or 0)))
            except Exception as e:
                self.q.put(("vo_aligned", a, nm, text, [], 0.0, "%s: %s" % (type(e).__name__, str(e)[:200])))
        threading.Thread(target=work, daemon=True).start()

    def _ev_vo_aligned(self, a, nm, text, segs, dur, err=""):
        self.busy_ai = False
        self.send_btn.configure(state="normal")
        vo = self.vo
        if not segs:
            vo["stage"] = "wait_audio"
            self.add_sys("Не получилось разобрать файл озвучки: %s. Проверьте, что это голос, и прикрепите ещё раз." % (err or "нет речи"), "err")
            return
        lines = vo["lines"]
        voice = []
        for (t0, t1, _), l in zip(segs, lines):
            who = l["who"]
            if who.lower() in ("диктор", "автор", "рассказчик", "narrator", "дауыс", "диктор-голос"):
                who = "narrator"
            st = round(max(0.0, t0 - 0.05), 2)          # реплика стоит в ролике ровно там же, где в файле
            voice.append({"t": st, "audio": nm, "from": st,
                          "to": round(t1 + 0.12, 2), "who": who, "text": l["text"]})
        self.audio_files[nm] = {"path": a["path"], "segments": [(x[0], x[1], l["text"]) for x, l in zip(segs, lines)]}
        total = max(dur, segs[-1][1]) + 0.6
        tbl = "\n".join("[%.2f–%.2f] %s (%s): %s" % (v["t"], v["to"], v["who"], l["emo"] or "—", l["text"])
                        for v, l in zip(voice, lines))
        self.add_sys("Озвучка привязана: %d реплик, %.1f с. ИИ собирает ролик под неё…" % (len(voice), total), "ok")
        vo["stage"] = "build"
        code = vo.get("chars") or ""
        self.vo = None
        self._step2(
            "ШАГ 3 из 3 — ВИДЕО ПОД МОЮ ОЗВУЧКУ («%s», %.1f с). Реплики уже привязаны к голосу (секунды в ролике):\n%s\n\n"
            "Вставь в код ДОСЛОВНО:\nDURATION = %.1f\nVOICE = %s\n\n"
            "Сделай ПОЛНЫЙ код ролика как оригинал по «РАЗБОРУ РОЛИКА»: те же фоны, композиция, движение камеры, переходы, "
            "эффекты и ритм, но сцены растяни/сожми так, чтобы каждая реплика шла на своей сцене. Говорящий персонаж в кадре, "
            "крупнее и повёрнут к камере, рот по голосу (2D: mouth=c.voice(t, \"имя\"), 3D: who=\"имя\"), эмоция из скобок "
            "на лице и в позе; слушатели реагируют. Сцены без персонажа — для narrator. Субтитры c.subtitles(t). "
            "Музыка тише голоса (MUSIC_VOLUME 0.12–0.18), SFX на акцентах. Функции персонажей ch_… вставь БЕЗ ИЗМЕНЕНИЙ.%s"
            "\nУтверждённый лист персонажей:\n```nbsvideo\n%s\n```"
            % (nm, total, tbl, total, json.dumps(voice, ensure_ascii=False), ("\nМоя приписка: " + text) if text else "", code))

    def chars_again(self):
        ch = self.chars
        if self.busy_ai or not ch or ch.get("stage") != "show":
            return
        self._chars_lock()
        self.add_me("Другой вариант персонажей")
        ch.update(stage="make", qa=0, fixes=0)
        self.msgs.append({"role": "user", "content": [{"type": "text", "text":
                          "Сделай ДРУГОЙ вариант листа персонажей (ещё ближе к рисовке оригинала). " + CHAR_STEP}]})
        self._ask()

    def _step2(self, text):
        self._last_step = text
        name, W, H = self._format()
        self.msgs.append({"role": "user", "content": [{"type": "text", "text": text +
                          "\n\n[Формат видео в программе: %d×%d, %d к/с]" % (W, H, int(self.fps.get() or 30))}]})
        self._force_build = True
        self._ask()
        return True

    def _ev_deep_fail(self, err, shown, blocks, studies, req):
        """Разбор не удался — отправляем обычный запрос с кадрами из листов."""
        self.busy_ai = False
        self.send_btn.configure(state="normal")
        self._ai_paint(shown + "\n_Разбор прерван._", final=True)
        hint = ""
        try:
            hint = self.G["error_hint"](err) or ""
        except Exception:
            pass
        self.add_sys("Полный разбор не получился: %s %s" % (err, hint), "err")
        if "auth" in err.lower() or "401" in err:
            return
        content = list(blocks)
        for a in studies:
            for f in self._keyframes(a["study"], 12):
                content.append({"type": "text", "text": "Кадр t=%.2f с:" % f["t"]})
                content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                            "data": base64.b64encode(Path(f["path"]).read_bytes()).decode()}})
            content.append({"type": "text", "text": ai_study.summary_text(a["study"], a["study"].get("segments"))})
        content.append({"type": "text", "text": req})
        self.msgs.append({"role": "user", "content": content})
        self._ask()

    def _strip(self, frames):
        if not ImageTk or not frames:
            return None
        try:
            h = self.px(84)
            ims = []
            for f in frames:
                im = Image.open(f).convert("RGB")
                im.thumbnail((h * 2, h))
                ims.append(im)
            W = sum(i.width for i in ims) + 4 * (len(ims) - 1)
            out = Image.new("RGB", (W, h), (20, 20, 24))
            x = 0
            for im in ims:
                out.paste(im, (x, (h - im.height) // 2))
                x += im.width + 4
            ph = ImageTk.PhotoImage(out)
            self._imgs.append(ph)
            return ph
        except Exception:
            return None

    def _format(self):
        for n, w, h in FORMATS:
            if n == self.fmt.get():
                return n, w, h
        return FORMATS[0]

    def _api_messages(self):
        """История для API: последние 40 сообщений; картинки оставляем только в двух последних сообщениях с картинками."""
        msgs = self.msgs[-40:]
        while msgs and msgs[0]["role"] != "user":
            msgs = msgs[1:]
        with_img = [i for i, m in enumerate(msgs) if isinstance(m["content"], list)
                    and any(b.get("type") == "image" for b in m["content"])]
        keep = set(with_img[-2:])
        out = []
        for i, m in enumerate(msgs):
            c = m["content"]
            if isinstance(c, list) and i not in keep:
                c = [b if b.get("type") != "image" else None for b in c]
                c = [b for b in c if b] or [{"type": "text", "text": "(картинки были показаны раньше)"}]
                if not any(b.get("type") == "text" for b in c):
                    c.append({"type": "text", "text": "(картинки были показаны раньше)"})
            out.append({"role": m["role"], "content": c})
        return out

    def _ask(self):
        if self.site.get():
            return self._ask_site()
        self.busy_ai = True
        self.send_btn.configure(state="disabled")
        self._stream = ""
        self._ai_begin()
        key, web = self._key(), self.web.get()
        msgs = self._api_messages()
        threading.Thread(target=self._ask_worker, args=(key, msgs, web), daemon=True).start()

    # ================================================================ ИИ через сайт Claude (подписка)
    SITE_RULES = ("ВАЖНО ДЛЯ ЭТОГО ЧАТА: ты работаешь как AI-сценарист программы NBS PREMIUM. Отвечай прямо в сообщении, "
                  "НИКОГДА не создавай артефакты, файлы и документы — даже если код очень длинный. Весь код — в обычном "
                  "блоке ```nbsvideo``` прямо в тексте ответа (как требуют инструкции ниже), чтобы его можно было "
                  "скопировать кнопкой «Копировать» под ответом.")
    SITE_ASK_CODE = ("Пришли, пожалуйста, ПОЛНЫЙ код одним блоком ```nbsvideo``` прямо в тексте сообщения — без артефактов, "
                     "файлов и документов, без сокращений.")

    def _site_wants_code(self):
        ch, vo, fl = self.chars, getattr(self, "vo", None), self.flow
        return bool((ch and ch.get("stage") in ("make", "qa")) or (vo and vo.get("stage") == "build")
                    or (fl and fl.get("await") == "fix"))

    def _blk_text(self, content, imgs):
        if isinstance(content, str):
            return content
        out = []
        for b in content:
            if b.get("type") == "text":
                out.append(b.get("text", ""))
            elif b.get("type") == "image":
                imgs.append(b)
        return "\n".join(out)

    def _site_build_prompt(self):
        new = self.msgs[self._site_upto:] if self._site_upto <= len(self.msgs) else self.msgs[-1:]
        if not new:
            new = self.msgs[-1:]
        imgs, parts = [], []
        if self._site_upto == 0:
            parts.append(self.SITE_RULES + "\n\n=== ИНСТРУКЦИИ ПРОГРАММЫ (выполняй как системные) ===\n" + SYSTEM.strip())
            hist = new[:-1][-38:]
            if hist:
                parts.append("=== ИСТОРИЯ РАЗГОВОРА ===")
                for m in hist:
                    t = self._blk_text(m["content"], [])
                    parts.append(("[Я]: " if m["role"] == "user" else "[Ты]: ") + t)
            last = new[-1:]
        else:
            last = new
        parts.append("=== МОЁ НОВОЕ СООБЩЕНИЕ ===" if self._site_upto == 0 else "")
        for m in last:
            parts.append(self._blk_text(m["content"], imgs))
        return "\n\n".join(p for p in parts if p).strip(), imgs

    def _site_copy(self, text=None):
        text = text or self._site_prompt
        try:
            self.page.clipboard_clear()
            self.page.clipboard_append(text)
            self.page.update()
        except Exception:
            pass

    def _site_imgs(self, imgs):
        """Картинки нельзя передать через буфер вместе с текстом: кладём в папку и открываем её — их перетаскивают в окно Claude."""
        d = self.root / "for_claude"
        try:
            shutil.rmtree(d, ignore_errors=True)
            d.mkdir(parents=True, exist_ok=True)
            for i, b in enumerate(imgs[:20]):
                (d / ("kadr_%02d.jpg" % (i + 1))).write_bytes(base64.b64decode(b["source"]["data"]))
            if sys.platform == "win32":
                os.startfile(str(d))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(d)])
        except Exception:
            pass
        return d

    def _browser(self):
        la, pf, pf86 = os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")
        cands = [os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"), os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
                 os.path.join(la, r"Microsoft\Edge\Application\msedge.exe"), os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
                 os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"), os.path.join(la, r"Google\Chrome\Application\chrome.exe"),
                 "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
        for c in cands:
            if c and os.path.isfile(c):
                return c
        for n in ("msedge", "google-chrome", "chromium", "chrome"):
            w = shutil.which(n)
            if w:
                return w
        return None

    def open_claude_window(self, new=False):
        """Отдельное окно claude.ai (как приложение, без адресной строки). Вход в аккаунт — один раз, окно его запоминает."""
        if self._site_proc is not None and self._site_proc.poll() is None and not new:
            return
        url = "https://claude.ai/new"
        exe = self._browser()
        if not exe:
            import webbrowser
            webbrowser.open(url)
            return
        prof = self.root / "claude_web_profile"
        prof.mkdir(parents=True, exist_ok=True)
        try:
            sw, sh = self.page.winfo_screenwidth(), self.page.winfo_screenheight()
            w, h = min(960, sw // 2), max(600, sh - 90)
            pos = "--window-position=%d,%d" % (max(0, sw - w - 8), 8)
            size = "--window-size=%d,%d" % (w, h)
        except Exception:
            pos, size = "--window-position=600,10", "--window-size=900,900"
        try:
            self._site_proc = subprocess.Popen([exe, "--app=" + url, "--user-data-dir=" + str(prof), "--no-first-run",
                                                "--no-default-browser-check", pos, size])
        except Exception as e:
            messagebox.showerror("Claude", "Не удалось открыть окно Claude: %s" % e)

    def _site_toggled(self):
        on = bool(self.site.get())
        try:
            self.G["save_app_settings"](claude_site=on)
        except Exception:
            pass
        self._site_upto = 0
        if on:
            if self.qa.get():
                self.qa.set(False)
            self.add_sys("Режим «через сайт Claude»: ИИ отвечает в окне claude.ai под вашим аккаунтом (подписка Pro/Max), "
                         "деньги за API не тратятся. Проверку кадров ИИ я выключил — в этом режиме она требовала бы много ручных шагов.")
            self.open_claude_window()
        else:
            self.add_sys("Режим API: ИИ снова работает по ключу Anthropic.")

    def _ask_site(self):
        self.busy_ai = True
        self.send_btn.configure(state="disabled")
        self._site_prompt, imgs = self._site_build_prompt()
        self._site_copy()
        first = not (self._site_proc is not None and self._site_proc.poll() is None)
        self.open_claude_window()
        note = ("Задание скопировано. В окне Claude нажмите Ctrl+V и Enter. Когда Claude ответит — нажмите «Копировать» под его "
                "ответом и затем «Вставить ответ Claude» здесь.")
        if first:
            note += " Первый раз войдите в свой аккаунт Claude в этом окне — дальше вход запоминается."
        if self._site_upto == 0 and len(self.msgs) > 1:
            note += " (Начните в окне Claude НОВЫЙ чат: в задании вся история разговора.)"
        if imgs:
            d = self._site_imgs(imgs)
            note += " К сообщению есть картинки (%d шт.): я открыл папку %s — перетащите их в окно Claude перед отправкой." % (len(imgs), d)
        self.add_sys(note)
        self._btn_row([("Вставить ответ Claude", self._site_paste), ("Скопировать задание ещё раз", self._site_copy),
                       ("Отмена", self._site_cancel)], "ответ берётся из буфера обмена")

    def _site_paste(self):
        try:
            text = self.page.clipboard_get()
        except Exception:
            text = ""
        text = (text or "").strip()
        if not text or text == self._site_prompt.strip():
            return messagebox.showinfo("Claude", "В буфере нет ответа Claude. В окне Claude нажмите «Копировать» под ответом "
                                       "(значок двух листков), затем снова «Вставить ответ Claude».")
        code = R.extract_code(text)
        if not code and "def frame" in text:
            # скопировали код из артефакта/файла Claude — он без обёртки ``` — оборачиваем сами
            text = "```nbsvideo\n" + text.strip("`\n ") + "\n```"
            code = R.extract_code(text)
        if not code and self._site_wants_code():
            self.add_sys("В скопированном ответе нет кода ролика. Скорее всего, Claude сделал код отдельным файлом (артефактом) — "
                         "тогда откройте этот файл в окне Claude и нажмите «Копировать» в нём, а потом снова «Вставить ответ Claude». "
                         "Или нажмите «Попросить код в сообщении», вставьте просьбу в Claude (Ctrl+V, Enter) и скопируйте новый ответ.", "err")
            self._btn_row([("Вставить ответ Claude", self._site_paste),
                           ("Попросить код в сообщении", lambda: (self._site_copy(self.SITE_ASK_CODE),
                                                                   self.add_sys("Просьба скопирована — вставьте её в окно Claude (Ctrl+V, Enter)."))),
                           ("Отмена", self._site_cancel)], "ответ берётся из буфера обмена")
            return
        self._vo_lock()
        self._site_upto = len(self.msgs) + 1
        self._ai_begin()
        self._ev_done(text)

    def _site_cancel(self):
        self._vo_lock()
        self.busy_ai = False
        self.send_btn.configure(state="normal")
        if self.msgs and self.msgs[-1]["role"] == "user":
            self.msgs.pop()
        self.add_sys("Запрос в Claude отменён.")
        self._save_chat()

    def _ask_worker(self, key, msgs, web):
        anthropic = self.G.get("anthropic")
        model = self.G.get("CLAUDE_MODEL") or "claude-sonnet-5-5"
        cin, cout = (self.G.get("CLAUDE_IN_PER_TOKEN") or 3e-6), (self.G.get("CLAUDE_OUT_PER_TOKEN") or 15e-6)
        text, usage = "", None
        try:
            client = anthropic.Anthropic(api_key=key)
            kw = dict(model=model, max_tokens=64000, system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
                      messages=msgs)
            tries = [True, False] if web else [False]
            last = None
            no_think = [True]
            for use_tools in tries:
                k2 = dict(kw)
                if use_tools:
                    k2["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 4}]
                if no_think[0]:
                    # весь лимит ответа — на текст и код (без скрытых «размышлений», которые съедали ответ целиком)
                    k2["thinking"] = {"type": "disabled"}
                try:
                    text = ""
                    if hasattr(client.messages, "stream"):
                        with client.messages.stream(**k2) as st:
                            for d in st.text_stream:
                                text += d
                                self.q.put(("delta", text))
                            fm = st.get_final_message()
                    else:
                        fm = client.messages.create(**k2)
                        text = "".join(getattr(b, "text", "") for b in fm.content if getattr(b, "type", "") == "text")
                    usage = getattr(fm, "usage", None)
                    self._spend(usage, cin, cout)
                    usage = None
                    # ответ оборвался на лимите — просим продолжить с того же места (до 4 раз)
                    for _ in range(4):
                        if getattr(fm, "stop_reason", "") != "max_tokens":
                            break
                        if not text.strip():
                            break           # продолжать пустоту бессмысленно — не тратим деньги
                        self.q.put(("sys", "Ответ длинный — ИИ продолжает писать…"))
                        more, fm = self._continue(client, k2, text)
                        text += more
                        self.q.put(("delta", text))
                    last = None
                    break
                except Exception as e:
                    last = e
                    if no_think[0] and not text and "thinking" in str(e).lower():
                        no_think[0] = False       # модель не принимает этот параметр — повторяем без него
                        k2.pop("thinking", None)
                        try:
                            tries.insert(tries.index(use_tools) + 1, use_tools)
                        except Exception:
                            pass
                        continue
                    if use_tools and not text:
                        self.q.put(("sys", "Поиск в интернете недоступен для этого ключа — отвечаю без него."))
                        continue
                    raise
            if last:
                raise last
            if not text.strip():
                raise RuntimeError("ИИ вернул пустой ответ (весь лимит ушёл без текста). Отправьте запрос ещё раз "
                                   "(или нажмите «Повторить», если кнопка есть)")
            self.q.put(("done", text))
        except Exception as e:
            self.q.put(("fail", "%s: %s" % (type(e).__name__, str(e)[:400]), text))

    def _spend(self, usage, cin, cout):
        if usage is None:
            return
        try:
            u_in = (usage.input_tokens or 0) + (getattr(usage, "cache_creation_input_tokens", 0) or 0) * 1.25 + \
                   (getattr(usage, "cache_read_input_tokens", 0) or 0) * 0.1
            self.G["spend"](u_in * cin + usage.output_tokens * cout, "AI-сценарист")
        except Exception:
            pass

    def _continue(self, client, kw, text):
        """Продолжение оборванного ответа: сначала «дописыванием» ответа, если модель не умеет — просьбой в чате."""
        cin, cout = (self.G.get("CLAUDE_IN_PER_TOKEN") or 3e-6), (self.G.get("CLAUDE_OUT_PER_TOKEN") or 15e-6)
        variants = [kw["messages"] + [{"role": "assistant", "content": text.rstrip()}],
                    kw["messages"] + [{"role": "assistant", "content": text},
                                      {"role": "user", "content": "Ответ оборвался. Продолжи РОВНО с места обрыва, без повторов и "
                                                                  "без вступления (последние строки: " + text[-300:] + ")"}]]
        err = None
        for i, msgs in enumerate(variants):
            try:
                k2 = dict(kw, messages=msgs)
                more = ""
                with client.messages.stream(**k2) as st:
                    for d in st.text_stream:
                        more += d
                        self.q.put(("delta", text + (more if i == 0 else "\n" + more)))
                    fm = st.get_final_message()
                self._spend(getattr(fm, "usage", None), cin, cout)
                return (more if i == 0 else "\n" + more), fm
            except Exception as e:
                err = e
        raise err

    # ================================================================ цикл событий
    def _poll(self):
        try:
            last_delta = None
            while True:
                try:
                    ev = self.q.get_nowait()
                except queue.Empty:
                    break
                k = ev[0]
                if k == "delta":
                    last_delta = ev[1]
                    continue
                if last_delta is not None:
                    self._ai_paint(last_delta)
                    last_delta = None
                getattr(self, "_ev_" + k)(*ev[1:])
            if last_delta is not None and time.time() - self._last_paint > 0.08:
                self._last_paint = time.time()
                self._ai_paint(last_delta)
            elif last_delta is not None:
                self.q.put(("delta", last_delta))
        except Exception:
            traceback.print_exc()
        self.page.after(50, self._poll)

    def _ev_chips(self):
        self._chips()

    def _ev_sys(self, text, tag="sys"):
        self.add_sys(text, tag)

    def _ev_status(self, text, k=None, color=None):
        self.st.configure(text=text, fg=color or self.C["MUTED"])
        if k is not None:
            self._pb_set(k)

    def _ev_preview(self, path, note=""):
        self._pv_show(path)
        if note:
            self.add_sys(note)
        self.add_image(path, self.px(200))

    def _ev_fail(self, err, partial=""):
        self.busy_ai = False
        self.send_btn.configure(state="normal")
        self._flush_sys()
        if partial:
            self._ai_paint(partial, final=True)
            self.msgs.append({"role": "assistant", "content": partial})
        else:
            self._ai_paint("")
            if self.msgs and self.msgs[-1]["role"] == "user":
                self.msgs.pop()
        hint = ""
        try:
            hint = self.G["error_hint"](err) or ""
        except Exception:
            pass
        self.add_sys("Ошибка ИИ: %s %s" % (err, hint), "err")
        self.flow = None
        self._busy_render = False
        step = getattr(self, "_last_step", None)
        if step and not partial:
            self._btn_row([("Повторить", lambda: (self._vo_lock(), self._step2(step)))], "запрос отправится ещё раз")
        self._save_chat()

    def _ev_done(self, text):
        if not (text or "").strip():
            return self._ev_fail("ИИ вернул пустой ответ.")
        self._last_step = None
        self.busy_ai = False
        self.send_btn.configure(state="normal")
        self._ai_paint(text, final=True)
        self._flush_sys()
        self.msgs.append({"role": "assistant", "content": text})
        self._save_chat()
        code = R.extract_code(text)
        fl = self.flow
        if not (fl and fl.get("await")) and self._chars_done(text, code):
            return
        if not code and not (fl and fl.get("await")) and self._vo_script_ready(text):
            return
        if fl and fl.get("await") == "qa":
            if code:
                fl["qa"] += 1
                self.add_sys("ИИ нашёл, что улучшить, и прислал исправленный код. Проверяю снова…")
                return self._run_flow(code)
            self.add_sys("Кадры проверены — собираю видео целиком.", "ok")
            return self._render_full(fl["code"])
        if fl and fl.get("await") == "fix":
            if code:
                fl["fixes"] += 1
                return self._run_flow(code)
            self.add_sys("ИИ не прислал исправленный код — сборка остановлена.", "err")
            self.flow = None
            self._busy_render = False
            return
        if code:
            self.code = code
            if self.auto.get() or self._force_build:
                self._force_build = False
                self.start_video(code, fresh=True)

    def _ev_video(self, res):
        self.flow = None
        self._busy_render = False
        self._pb_set(1.0)
        self.st.configure(text="Готово: %.1f с, %s×%s. Нажмите «Смотреть»." % (res.get("duration", 0), res.get("W"), res.get("H")),
                          fg=self.C["GOOD"])
        self.last_video = res["video"]
        self._pv_show(res.get("thumb"))
        self.add_video_card(res)
        self._refresh_renders()
        try:
            self.app.write_log("ГОТОВО: AI-сценарист собрал видео %s" % res["video"])
        except Exception:
            pass

    def _ev_flow_error(self, res):
        """Код не запустился: отдаём ошибку ИИ на исправление."""
        fl = self.flow or {"fixes": 0, "qa": 0}
        err = res.get("error", "?")
        where = {"check": "проверка кода", "load": "запуск кода", "frame": "кадр t=%s с" % res.get("t"),
                 "encode": "сборка mp4", "engine": "движок"}.get(res.get("stage"), res.get("stage"))
        if res.get("stage") in ("encode", "engine") or fl["fixes"] >= MAX_FIX:
            self._busy_render = False
            if getattr(self, "last_video", None) and Path(self.last_video).exists() and self.flow is None:
                return            # видео уже готово — повторный сбой не показываем
            self.add_sys("Не получилось собрать видео (%s): %s" % (where, err), "err")
            self.st.configure(text="Ошибка: " + err[:160], fg=self.C["BAD"])
            self.flow = None
            return
        self.add_sys("Нашёл ошибку в коде (%s): %s — ИИ исправляет (попытка %d из %d)…"
                     % (where, err[:200], fl["fixes"] + 1, MAX_FIX), "err")
        fl["await"] = "fix"
        self.flow = fl
        self.msgs.append({"role": "user", "content": [{"type": "text", "text":
                          "Код видео не запустился. Этап: %s. Ошибка: %s\nИсправь и пришли ПОЛНЫЙ исправленный код "
                          "одним блоком ```nbsvideo```. Коротко, без объяснений." % (where, err)}]})
        self._ask()

    def _ev_qa(self, sheet, compare=False, checks=()):
        fl = self.flow
        fl["await"] = "qa"
        auto = ""
        if checks:
            auto = ("\n\nАВТОПРОВЕРКА ПРОГРАММЫ (точные замеры по кадрам — исправь ОБЯЗАТЕЛЬНО, ГОТОВО-OK сейчас нельзя):\n- "
                    + "\n- ".join(checks[:12]))
        if compare:
            self.add_sys("Сверка с оригиналом: слева кадр оригинала, справа копия в ту же секунду.")
            self.add_image(sheet, self.px(240))
            self.add_sys("ИИ ищет отличия от оригинала…")
            self.msgs.append({"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.b64encode(Path(sheet).read_bytes()).decode()}},
                {"type": "text", "text":
                 "Сверка с оригиналом: слева ОРИГИНАЛ, справа твоя КОПИЯ в ту же секунду (время подписано). Сравни как строгий "
                 "режиссёр: композиция и размеры, цвета фона и объектов, текст (слова, размер, позиция, цвет), персонажи и позы, "
                 "камера, что происходит в эту секунду. Отдельно проверь дефекты: обрезанный/налезающий текст, объекты за краем, "
                 "пустые кадры. Персонажи должны быть СВОИ, но по роли и месту как в оригинале. Если копия совпадает с оригиналом "
                 "и дефектов нет — ответь ровно одной строкой: ГОТОВО-OK. Иначе — 1–3 строки, что исправил, и ПОЛНЫЙ "
                 "исправленный код одним блоком ```nbsvideo```." + auto}]})
            return self._ask()
        self.add_sys("ИИ проверяет пробные кадры…")
        blk = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": base64.b64encode(Path(sheet).read_bytes()).decode()}},
               {"type": "text", "text":
                "Это пробные кадры твоего видео (время подписано). Проверь как строгий режиссёр монтажа: обрезанный "
                "или налезающий текст, персонажи за краем кадра или друг на друге, текст поверх лиц, пустые/скучные/тёмные "
                "кадры, нечитаемые мелкие надписи, неправильные цвета, ошибки в словах; говорящий персонаж виден, повёрнут "
                "к камере и у него открыт рот; эмоции лиц соответствуют моменту; камера не стоит на месте; в 3D — нет "
                "предметов, торчащих сквозь персонажей, персонажи стоят на земле, а не висят; несовпадение с моей просьбой "
                "и примером. Если всё хорошо — ответь ровно одной строкой: ГОТОВО-OK. Если есть дефекты — 1–3 строки, что "
                "исправил, и ПОЛНЫЙ исправленный код одним блоком ```nbsvideo```." + auto}]
        self.msgs.append({"role": "user", "content": blk})
        self._ask()

    # ================================================================ сборка видео
    def start_video(self, code, fresh=False):
        if self.proc is not None or self._busy_render or self._full_running:
            return messagebox.showinfo("Видео", "Сейчас уже собирается видео. Нажмите «Стоп» или подождите.")
        self.code = code
        if fresh or not self.flow:
            self.flow = {"fixes": 0, "qa": 0}
        self._run_flow(code)

    # ---- ассеты
    def _assets_spec(self, code):
        import ast
        try:
            for n in ast.parse(code).body:
                if isinstance(n, ast.Assign) and any(isinstance(t_, ast.Name) and t_.id == "ASSETS" for t_ in n.targets):
                    v = ast.literal_eval(n.value)
                    return v if isinstance(v, dict) else {}
        except Exception:
            return {}
        return {}

    def _asset_path(self, name, spec):
        import hashlib
        h = hashlib.sha1(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
        ext = ".png" if "image" in spec else ".mp4" if "video" in spec else ".mp3"
        d = self.root / "assets"
        d.mkdir(exist_ok=True)
        return d / (h + ext)

    def _assets_plan(self, code):
        """-> (что создать [(имя, spec, путь, цена, ключ)], готовые {имя: путь}, пропущенные [текст])."""
        specs = self._assets_spec(code)
        todo, ready, skip = [], {}, []
        G = self.G
        img_price = 0.04
        try:
            img_price = float(G["IMAGE_PRICES"].get((G["IMAGE_MODEL"], G["IMAGE_QUALITY"]), 0.04))
        except Exception:
            pass
        okey = fkey = ""
        try:
            okey, fkey = self.app.okey.get().strip(), self.app.fkey.get().strip()
        except Exception:
            pass
        for name, sp in list(specs.items())[:16]:
            if not isinstance(sp, dict):
                continue
            p = self._asset_path(name, sp)
            if p.exists() and p.stat().st_size > 1000:
                ready[name] = (sp, p)
                continue
            if "image" in sp:
                price, key, kn = img_price, okey, "OpenAI"
            elif "video" in sp:
                q = "eco" if sp.get("quality") == "eco" else "std"
                try:
                    price = float(G["AI_QUALITY"][q][1])
                except Exception:
                    price = 0.35
                key, kn = fkey, "fal.ai"
            elif "music" in sp:
                price, key, kn = float(G.get("AI_MUSIC_PRICE") or 0.2), fkey, "fal.ai"
            else:
                continue
            if not key:
                skip.append("%s (нужен ключ %s)" % (name, kn))
                continue
            todo.append((name, sp, p, price, key))
        return todo, ready, skip

    def _make_asset(self, name, sp, p, key, done):
        G = self.G
        if "image" in sp:
            size = {"portrait": "1024x1536", "landscape": "1536x1024", "square": "1024x1024"}.get(sp.get("size"), None)
            if not size:
                _, W, H = self._format()
                size = "1024x1536" if H > W else "1536x1024" if W > H else "1024x1024"
            G["make_image"](G["OpenAI"](api_key=key), str(sp["image"]) + ". No text, no watermark.", p, size=size)
        elif "video" in sp:
            src = sp.get("from")
            img = done.get(src)
            if not img:
                raise RuntimeError("для клипа «%s» нет картинки «%s»" % (name, src))
            self._fal_clip(key, img, str(sp["video"]), p, "eco" if sp.get("quality") == "eco" else "std")
        elif "music" in sp:
            G["fal_audio"](key, str(sp["music"]), float(sp.get("seconds", 30)), p)

    def _fal_clip(self, key, img_path, motion, out_path, quality):
        """Оживление картинки на fal.ai без обрезки (подходит и для вертикального видео)."""
        G = self.G
        im = Image.open(img_path).convert("RGB")
        im.thumbnail((1536, 1536))
        import io
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
        uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        model, price = G["AI_QUALITY"].get(quality, G["AI_QUALITY"]["std"])
        body = {"prompt": (motion + " " + (G.get("MOTION_SUFFIX") or "")).strip(), "image_url": uri}
        if quality != "eco":
            body.update({"duration": "5", "negative_prompt": "blur, distort, low quality, text, watermark, morphing faces"})
        job = G["fal_call"](key, "POST", "%s/%s" % (G["FAL_BASE"], model), body)
        t0 = time.time()
        while True:
            st = G["fal_call"](key, "GET", job["status_url"])
            if st.get("status") == "COMPLETED":
                break
            if time.time() - t0 > 900:
                raise RuntimeError("fal.ai: превышено время ожидания клипа")
            time.sleep(4)
        res = G["fal_call"](key, "GET", job["response_url"])
        import urllib.request
        urllib.request.urlretrieve(res["video"]["url"], str(out_path))
        try:
            G["spend"](price, "живой кадр (AI-сценарист)")
        except Exception:
            pass

    def _run_flow(self, code):
        todo, ready, skip = self._assets_plan(code)
        if skip:
            self.add_sys("Без ключей не создам: %s — вместо них будут заглушки." % ", ".join(skip))
        if todo:
            cost = sum(x[3] for x in todo)
            what = ", ".join("%s (%s)" % (n, "картинка" if "image" in sp else "клип" if "video" in sp else "музыка")
                             for n, sp, _, _, _ in todo)
            if not messagebox.askyesno("ИИ-ассеты", "Для видео ИИ хочет создать: %s.\nПримерно $%.2f по вашим ключам. Создать?"
                                       % (what, cost)):
                self.add_sys("Ассеты не созданы — вместо них будут заглушки.")
                todo = []
        self._assets_todo, self._assets_ready = todo, ready
        self._busy_render = True
        fl = self.flow or {"fixes": 0, "qa": 0}
        fl["code"], fl["await"] = code, None
        self.flow = fl
        self.code = code
        self._ev_status("Проверяю код и рисую пробные кадры…", 0.02)
        threading.Thread(target=self._flow_worker, args=(code, fl["qa"] < MAX_QA and self.qa.get()), daemon=True).start()

    def _new_job_dir(self):
        d = self.root / "renders" / time.strftime("%Y-%m-%d_%H-%M-%S")
        k = 1
        while d.exists():
            k += 1
            d = d.with_name(d.name.split("~")[0] + "~%d" % k)
        d.mkdir(parents=True)
        return d

    def _do_assets(self):
        """Создаёт заказанные ассеты (в фоне) и регистрирует их для кода сцены."""
        todo, ready = getattr(self, "_assets_todo", []), getattr(self, "_assets_ready", {})
        done = {}
        for name, (sp, p) in ready.items():
            done[name] = str(p)
        order = sorted(todo, key=lambda x: 1 if "video" in x[1] else 0)       # клипы после картинок
        for i, (name, sp, p, price, key) in enumerate(order):
            self.q.put(("status", "Создаю ассет %d из %d: %s…" % (i + 1, len(order), name), 0.03 + 0.05 * i / max(1, len(order))))
            try:
                self._make_asset(name, sp, p, key, done)
                done[name] = str(p)
                self.q.put(("sys", "Ассет «%s» готов." % name))
            except Exception as e:
                self.q.put(("sys", "Ассет «%s» не создан: %s" % (name, str(e)[:160]), "err"))
        specs = {n: sp for n, (sp, _) in ready.items()}
        specs.update({n: sp for n, sp, _, _, _ in todo})
        for name, path in done.items():
            sp = specs.get(name, {})
            if "image" in sp:
                self.images[name] = path
            elif "video" in sp:
                self.clips[name] = path
            elif "music" in sp:
                self.audio_files[name] = {"path": path, "segments": []}
        self._assets_todo = []

    def _job(self, d, mode):
        name, W, H = self._format()
        return {"code_path": str(d / "scene.py"), "out_dir": str(d), "mode": mode, "W": W, "H": H,
                "FPS": int(self.fps.get() or 30), "app_dir": str(self.app_dir), "images": dict(self.images),
                "clips": dict(self.clips), "audio_files": dict(self.audio_files), "home": str(self.root.parent),
                "max_seconds": 900, "clip_cache": str(self.root / "cache_clips")}

    def _flow_worker(self, code, do_qa):
        try:
            self._do_assets()
            d = self._new_job_dir()
            (d / "scene.py").write_text(code, encoding="utf-8")
            self._job_dir = d
            job = self._job(d, "preview")
            ref = self.ref
            if ref and do_qa:
                job["times"] = self._ref_times(ref)
            res = self._run_worker(job)
            if not res.get("ok"):
                self.q.put(("flow_error", res))
                return
            self.q.put(("preview", res["preview"], ""))
            checks = res.get("checks") or []
            if checks:
                self.q.put(("sys", "Автопроверка кадров нашла дефекты:\n• " + "\n• ".join(checks[:8])))
            # дефекты, найденные автопроверкой, ИИ исправляет всегда (если есть ключ), даже когда проверка ИИ выключена
            fl = self.flow or {}
            if not do_qa and checks and fl.get("qa", 0) < MAX_QA + 1 and self._key():
                do_qa = True
            if do_qa:
                self.q.put(("status", "ИИ проверяет пробные кадры…", 0.08))
                cmp_ = None
                if ref and res.get("frames") and abs(float(res.get("duration") or 0) - ref["dur"]) <= max(1.5, ref["dur"] * 0.25):
                    cmp_ = self._compare(ref, res["frames"], d)
                self.q.put(("qa", cmp_ or res["preview"], bool(cmp_), checks))
                return
            self._full_running = True
            try:
                self._render_job(job)
            finally:
                self._full_running = False
        except Exception as e:
            self.q.put(("flow_error", {"stage": "engine", "error": "%s: %s" % (type(e).__name__, e)}))

    @staticmethod
    def _ref_times(ref, n=8):
        """Секунды для сверки: середины сцен, равномерно по ролику."""
        sh = ref.get("shots") or []
        if len(sh) >= n:
            k = len(sh) / n
            pick = [sh[int(i * k + k / 2)] for i in range(n)]
            return [round((s["t0"] + s["t1"]) / 2, 2) for s in pick]
        ts = [round((s["t0"] + s["t1"]) / 2, 2) for s in sh]
        dur = ref["dur"]
        i = 0
        while len(ts) < min(n, 6):
            t = round(dur * (i + 0.5) / 6, 2)
            if all(abs(t - x) > 0.4 for x in ts):
                ts.append(t)
            i += 1
            if i > 12:
                break
        return sorted(ts)[:n]

    def _compare(self, ref, frames, d):
        """Лист «ОРИГИНАЛ | КОПИЯ» в одни и те же секунды."""
        try:
            pairs = []
            for i, (t, pth) in enumerate(frames):
                o = d / ("orig_%02d.jpg" % i)
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "%.3f" % float(t), "-i", ref["path"], "-frames:v", "1",
                                "-vf", "scale='min(540,iw)':-2", "-q:v", "4", str(o)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WIN)
                if o.exists():
                    pairs.append((float(t), str(o), pth))
            if len(pairs) < 2:
                return None
            return ai_study.compare_sheet(pairs, d / "compare.jpg")
        except Exception:
            return None

    def _render_full(self, code):
        if self.proc is not None or self._full_running:
            return
        self._full_running = True
        self._busy_render = True
        self._ev_status("Собираю видео…", 0.1)

        def go():
            try:
                d = getattr(self, "_job_dir", None)
                try:
                    same = d is not None and (d / "scene.py").read_text(encoding="utf-8") == code
                except Exception:
                    same = False
                if not same:
                    d = self._new_job_dir()
                    (d / "scene.py").write_text(code, encoding="utf-8")
                job = self._job(d, "full")
                self._render_job(job)
            except Exception as e:
                self.q.put(("flow_error", {"stage": "engine", "error": "%s: %s" % (type(e).__name__, e)}))
            finally:
                self._full_running = False
        threading.Thread(target=go, daemon=True).start()

    def _render_job(self, job):
        job = dict(job, mode="full")
        self.q.put(("status", "Собираю видео: озвучка, кадры, звук…", 0.1))
        res = self._run_worker(job)
        if res.get("ok") and res.get("video"):
            try:
                (Path(job["out_dir"]) / "meta.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
            self.q.put(("video", res))
        elif res.get("stopped"):
            self.q.put(("status", "Остановлено.", 0.0))
            self.flow = None
            self._busy_render = False
        else:
            self.q.put(("flow_error", res))

    def _run_worker(self, job):
        """Запуск движка. Строго по одному; любые внутренние сбои превращаются в понятный ответ, а не в падение."""
        with self._wlock:
            try:
                return self._run_worker_locked(job)
            except Exception as e:
                self.proc = None
                return {"ok": False, "stage": "engine", "error": "%s: %s" % (type(e).__name__, str(e)[:300])}

    def _run_worker_locked(self, job):
        jp = Path(job["out_dir"]) / ("job_%s.json" % job["mode"])
        jp.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        final = {"ok": False, "stage": "engine", "error": "движок ничего не вернул"}
        frozen = getattr(sys, "frozen", False)

        def handle(d):
            nonlocal final
            if "ok" in d:
                final = d
            if "p" in d:
                self.q.put(("status", d.get("msg") or "Собираю…", 0.1 + 0.88 * float(d["p"])))
            elif d.get("msg"):
                self.q.put(("sys", d["msg"]))
        if frozen:
            R.run_job(job, handle)
            return final
        py = sys.executable
        if sys.platform == "win32" and py.lower().endswith("pythonw.exe"):
            alt = Path(py).with_name("python.exe")
            if alt.exists():
                py = str(alt)
        # движку нужны те же библиотеки, что и программе (Python из Microsoft Store ставит их в папку пользователя)
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        env.pop("PYTHONNOUSERSITE", None)
        paths = [p for p in sys.path if p and os.path.isdir(p)]
        if env.get("PYTHONPATH"):
            paths.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(paths)
        self._stopped = False
        proc = subprocess.Popen([py, "-u", str(self.app_dir / "ai_render.py"), str(jp)], stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, creationflags=NO_WIN, cwd=str(self.app_dir), env=env)
        self.proc = proc
        try:
            for raw in proc.stdout:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    handle(json.loads(line))
                except ValueError:
                    final.setdefault("trace", "")
                    final["trace"] = (final.get("trace", "") + line + "\n")[-1500:]
            rc = proc.wait()
            if rc and rc < 0 or getattr(self, "_stopped", False):
                final = {"ok": False, "stopped": True}
        finally:
            if self.proc is proc:
                self.proc = None
            self._stopped = False
        tr = (final.get("trace") or "") + " " + str(final.get("error") or "")
        if not final.get("ok") and not final.get("stopped") and ("No module named" in tr or "ImportError" in tr):
            # отдельный процесс не видит библиотеки — собираем прямо в программе
            self.q.put(("sys", "Движок не нашёл библиотеку в отдельном процессе — собираю видео внутри программы."))
            final = {"ok": False, "stage": "engine", "error": "движок ничего не вернул"}
            try:
                R.run_job(job, handle)
            except Exception as e:
                final = {"ok": False, "stage": "engine", "error": "%s: %s" % (type(e).__name__, e)}
            return final
        if not final.get("ok") and final.get("trace") and final.get("error") == "движок ничего не вернул":
            last = [l for l in final["trace"].strip().splitlines() if l.strip()]
            final["error"] += ": " + (last[-1] if last else final["trace"][-300:])
        return final

    def stop(self):
        p = self.proc
        if p is not None:
            self._stopped = True
            try:
                p.terminate()
            except Exception:
                pass
        self.flow = None
        self._busy_render = False
        self._ev_status("Остановлено.", 0.0)

    # ================================================================ превью, список, код
    def _pv_empty(self):
        self.pv.delete("all")
        w, h = self.pv_w, self.pv_h
        self.pv.create_text(w / 2, h / 2 - self.px(10), text="🎬", fill=self.C["DIM"], font=self.FN.h2)
        self.pv.create_text(w / 2, h / 2 + self.px(22), text="Здесь появится видео", fill=self.C["DIM"], font=self.FN.small)

    def _pv_show(self, path):
        if not path or not ImageTk:
            return
        try:
            im = Image.open(path).convert("RGB")
            im.thumbnail((self.pv_w, self.pv_h))
            ph = ImageTk.PhotoImage(im)
            self._pv_img = ph
            self.pv.delete("all")
            self.pv.create_image(self.pv_w / 2, self.pv_h / 2, image=ph)
            if getattr(self, "last_video", None):
                r = self.px(26)
                cx, cy = self.pv_w / 2, self.pv_h / 2
                self.pv.create_oval(cx - r, cy - r, cx + r, cy + r, fill=self.C["ACCENT"], outline="")
                self.pv.create_polygon(cx - r * 0.32, cy - r * 0.45, cx - r * 0.32, cy + r * 0.45, cx + r * 0.5, cy,
                                       fill=self.C["ON_ACCENT"], outline="")
        except Exception:
            pass

    def _pb_set(self, k):
        k0 = self._pb_k
        k = max(0.0, min(1.0, float(k)))

        def paint(e):
            self._pb_k = k0 + (k - k0) * e
            self.pb.delete("all")
            w = max(1, self.pb.winfo_width())
            self.pb.create_rectangle(0, 0, int(w * self._pb_k), self.px(6), fill=self.C["ACCENT"], outline="")
        M = self.G.get("Motion")
        if M is not None:
            M.run(("aiw_pb", id(self)), 260, paint)
        else:
            paint(1.0)

    def _refresh_renders(self):
        self._renders = []
        self.lst.delete(0, "end")
        try:
            ds = sorted((self.root / "renders").iterdir(), reverse=True)
        except Exception:
            ds = []
        cur = getattr(self, "_job_dir", None)
        for d in ds:
            v = d / "video.mp4"
            if not v.exists() and d != cur and self.proc is None and time.time() - d.stat().st_mtime > 3600:
                shutil.rmtree(d, ignore_errors=True)
                continue
            if v.exists():
                try:
                    m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
                except Exception:
                    m = {}
                self._renders.append(str(v))
                self.lst.insert("end", "  %s   ·   %.0f с" % (d.name.replace("_", "  "), float(m.get("duration") or 0)))
        if self._renders and not getattr(self, "last_video", None):
            self.last_video = self._renders[0]

    def _open_sel(self):
        s = self.lst.curselection()
        if s:
            _open_path(self._renders[s[0]])

    def open_last(self):
        v = getattr(self, "last_video", None)
        if v and Path(v).exists():
            _open_path(v)
        else:
            messagebox.showinfo("Видео", "Видео ещё нет. Попросите ИИ в чате: «сделай видео про…».")

    def open_folder(self):
        v = getattr(self, "last_video", None)
        _open_path(Path(v).parent if v and Path(v).exists() else self.root / "renders")

    def show_code(self, code=None):
        code = code or self.code
        if not code:
            return messagebox.showinfo("Код", "Кода видео пока нет.")
        C, px, FN = self.C, self.px, self.FN
        top = tk.Toplevel(self.page)
        top.title("Код видео")
        top.configure(bg=C["BG"])
        top.geometry("%dx%d" % (px(820), px(640)))
        tx = tk.Text(top, wrap="none", bg="#141417", fg="#D8D8DE", font=FN.mono, bd=0, insertbackground=C["ACCENT"],
                     padx=px(12), pady=px(10), undo=True)
        tx.insert("1.0", code)
        tx.pack(fill="both", expand=True, padx=px(12), pady=(px(12), px(6)))
        r = tk.Frame(top, bg=C["BG"])
        r.pack(fill="x", padx=px(12), pady=(0, px(12)))

        def copy():
            top.clipboard_clear()
            top.clipboard_append(tx.get("1.0", "end-1c"))

        def rebuild():
            c2 = tx.get("1.0", "end-1c")
            top.destroy()
            self.add_sys("Собираю видео по исправленному вручную коду…")
            self.start_video(c2, fresh=True)
        self.RBtn(r, "Собрать с этим кодом", rebuild, variant="primary", height=34, pad=14).pack(side="left")
        self.RBtn(r, "Копировать", copy, variant="secondary", height=34, pad=12).pack(side="left", padx=(px(8), 0))

    # ================================================================ сохранение чата
    def _save_chat(self):
        try:
            out = []
            for m in self.msgs[-80:]:
                c = m["content"]
                if isinstance(c, list):
                    c = [b for b in c if b.get("type") == "text"] or [{"type": "text", "text": "(картинки)"}]
                out.append({"role": m["role"], "content": c})
            (self.root / "chat.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _load_chat(self):
        try:
            self.msgs = json.loads((self.root / "chat.json").read_text(encoding="utf-8"))
        except Exception:
            self.msgs = []
        if not self.msgs:
            self._hello()
            return
        for m in self.msgs:
            c = m["content"]
            if m["role"] == "user":
                txt = c if isinstance(c, str) else "\n".join(b.get("text", "") for b in c if b.get("type") == "text")
                txt = re.sub(r"\n*\[Формат видео в программе:[^\]]*\]", "", txt)
                if txt.startswith(("Код видео не запустился", "Это 6 пробных кадров", "Сверка с оригиналом",
                                   "Код листа персонажей не запустился", "Твой лист персонажей")):
                    continue
                if txt.startswith("Персонажи утверждены"):
                    txt = "Нравится — собрать видео"
                if "«РАЗБОР РОЛИКА»" in txt:
                    last = [b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text"][-1:] or [""]
                    txt = "🎞 ролик-пример разобран по кадрам\n" + re.sub(
                        r"\n*\[Формат видео в программе:[^\]]*\][\s\S]*", "", last[0])
                self.add_me(txt.strip())
            else:
                self._ai_begin()
                self._ai_paint(c if isinstance(c, str) else "", final=True)

    def _hello(self):
        self._ai_begin()
        self._ai_paint("Привет! Я **AI-сценарист**. Спросите что угодно — отвечу, как в обычном чате.\n\n"
                       "### Что я умею\n"
                       "- отвечать на любые вопросы, писать сценарии, названия, описания и теги для YouTube;\n"
                       "- **делать видео кодом**: напишите «сделай Shorts про…» — я нарисую ролик с голосами, "
                       "субтитрами, музыкой и звуками;\n"
                       "- **повторять ролик по примеру**: прикрепите видео и напишите «сделай такое же» — я изучу каждый кадр, "
                       "нарисую похожих персонажей (любых: люди, звери, роботы, 2D или 3D) с их эмоциями и характером, "
                       "спрошу язык и дам текст озвучки; вы озвучиваете (ElevenLabs и т. п.), прикрепляете файл — "
                       "и я собираю видео под вашу озвучку: рты, субтитры, сцены по репликам;\n"
                       "- **3D PRO**: объёмные герои-шарики, зефирки, летучие мыши с лицами и эмоциями, свет, тени, огонь, "
                       "снег, камера облётом — как в мультфильме (нужен браузер Edge или Chrome);\n"
                       "- **мультфильм**: люди в одежде, животные, стикмены, частицы, переходы между сценами;\n"
                       "- **звук**: голоса, смех, крики, удары, музыка в стиле trap, phonk, afro, lo-fi, эпик — синтез под ролик;\n"
                       "- **ваша озвучка**: прикрепите mp3 (например, ElevenLabs) — губы и субтитры подстроятся;\n"
                       "- **фотореализм**: реалистичные картинки и живые клипы ИИ по вашим ключам OpenAI и fal.ai;\n"
                       "- **длинные ролики** до 15 минут, сцена за сценой;\n"
                       "- исправлять: «сделай текст крупнее», «добавь второго героя», «сделай 60 секунд».\n\n"
                       "Перед сборкой программа сама проверяет пробные кадры (текст за краем, персонажи вне кадра, рот не "
                       "двигается под голос, тёмный кадр…), а я исправляю найденные дефекты.", final=True)

    def new_chat(self):
        if self.busy_ai:
            return
        if self.msgs:
            try:
                arch = self.root / ("chat_%s.json" % time.strftime("%Y%m%d_%H%M%S"))
                shutil.copy2(self.root / "chat.json", arch)
            except Exception:
                pass
        self.msgs, self.images, self.flow, self.code = [], {}, None, None
        self._site_upto = 0
        self.clips, self.audio_files = {}, {}
        self.ref = None
        self.chars = None
        self._char_btns = []
        self.vo = None
        self._vo_btns = []
        self._imgs = []
        self._w(lambda: self.chat.delete("1.0", "end"))
        self._save_chat()
        self._hello()
