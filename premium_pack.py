# -*- coding: utf-8 -*-
"""NBS SOFT ПРЕМИУМ: ИИ-мозг, свои ниши, каталог тем, наборы, серии, упаковка, монетизация.
Модуль подключается к app.py через install(globals()); без этого файла программа работает как обычная версия."""
import datetime
import json
import random
import re
import time
import uuid
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import premium_data as D


def install(g):
    """Подмешивает премиум-методы в класс App и берёт из app.py все его имена (цвета, виджеты, функции)."""
    globals().update({k: v for k, v in g.items() if not k.startswith("__") and k != "install"})
    app_cls = g["App"]
    for k, v in list(vars(PM).items()):
        if not k.startswith("__"):
            setattr(app_cls, k, v)
    orig_log = app_cls.write_log

    def write_log(self, msg):
        orig_log(self, msg)
        try:
            self.office_note(msg)
        except Exception:
            pass
    app_cls.write_log = write_log


# ---------------------------------------------------------------- хранилище
def p_dir():
    d = OUT_ROOT / "premium"
    d.mkdir(parents=True, exist_ok=True)
    return d


def p_load(name, default):
    try:
        return json.loads((p_dir() / name).read_text(encoding="utf-8"))
    except Exception:
        return default


def p_save(name, data):
    try:
        (p_dir() / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def p_clean(text):
    """Убирает разметку markdown из ответа ИИ: в чате она выглядит мусором."""
    t = str(text or "")
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"__(.+?)__", r"\1", t)
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"^\s*[-*]\s+", "• ", t, flags=re.M)
    t = t.replace("`", "")
    return t.strip()


def p_hero(h):
    """Герой из наборов (русские названия цветов) в формат библиотеки героев (hex-цвета)."""
    return dict(name=str(h["name"]), base=h.get("base") if h.get("base") in ("hero", "old", "kid", "woman") else "hero",
                hair=HERO_COLORS.get(h.get("hair"), h.get("hair") if str(h.get("hair", "")).startswith("#") else "#2b1b12"),
                jacket=HERO_CLOTHES.get(h.get("jacket"), h.get("jacket") if str(h.get("jacket", "")).startswith("#") else "#3f7fd6"),
                pants=HERO_CLOTHES.get(h.get("pants"), h.get("pants") if str(h.get("pants", "")).startswith("#") else "#7a8090"),
                skin=HERO_SKIN.get(h.get("skin"), h.get("skin") if str(h.get("skin", "")).startswith("#") else "#e8c39e"),
                hair_style=HERO_HAIR.get(h.get("hair_style"), h.get("hair_style") if h.get("hair_style") in ("short", "long", "bald") else "short"),
                glasses=bool(h.get("glasses")), beard=bool(h.get("beard")),
                hat=HERO_HATS.get(h.get("hat"), h.get("hat") if h.get("hat") in ("cap", "hat", "beanie") else ""),
                scarf=bool(h.get("scarf")), main=bool(h.get("main")))


def p_greeting():
    n = datetime.date.today().toordinal()
    return D.GREETINGS[n % len(D.GREETINGS)], D.MOTIVATION[(n * 7 + 3) % len(D.MOTIVATION)]


def p_chat_call(akey, system, history, max_tokens=1400):
    client = anthropic.Anthropic(api_key=akey)
    msg = client.messages.create(model=CLAUDE_MODEL, max_tokens=max_tokens, system=system, messages=history)
    try:
        u = msg.usage
        spend(u.input_tokens * CLAUDE_IN_PER_TOKEN + u.output_tokens * CLAUDE_OUT_PER_TOKEN, "ИИ-мозг")
    except Exception:
        spend(0.02, "ИИ-мозг")
    return "".join(b.text for b in msg.content if b.type == "text").strip()


def p_norm_history(items):
    """Чередование ролей user/assistant, начиная с user и заканчивая user."""
    out = []
    for it in items:
        role = "user" if it["who"] == "me" else "assistant"
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n" + it["text"]
        else:
            out.append({"role": role, "content": it["text"]})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def p_niche_ctx(n):
    if not n:
        return "The user has not described a niche yet."
    return ("Channel niche: %s. About: %s. Audience: %s. Tone: %s. Channel brand: %s. Saved heroes: %s. Saved art packs: %s. "
            "Saved script templates: %d." % (n.get("name", ""), n.get("about", ""), n.get("audience", ""), n.get("tone", ""),
                                             n.get("brand", ""), ", ".join(h.get("name", "") for h in n.get("heroes", [])) or "none",
                                             ", ".join(p.get("name", "") for p in n.get("packs", [])) or "none",
                                             len(n.get("templates", []))))


def p_extra_hint(n, pack=None):
    bits = []
    if n:
        bits.append("Channel niche: %s. Audience: %s. Tone: %s." % (n.get("name", ""), n.get("audience", ""), n.get("tone", "")))
    bits.append("Open with a hook in the very first sentence (a question, a threat or a promise), no greetings and no 'subscribe' at "
                "the start. Keep sentences short. Every few scenes add a small twist or open loop. End with a line that makes the "
                "viewer want the next video.")
    if pack:
        if pack.get("hint"):
            bits.append(str(pack["hint"]))
        if pack.get("cams"):
            bits.append("Preferred camera moves (field cam): " + ", ".join(pack["cams"]) + ".")
        if pack.get("overlays"):
            bits.append("Overlays seen in the reference video: " + str(pack["overlays"]))
        if pack.get("pace"):
            bits.append("Pace of the reference: " + str(pack["pace"]))
    return "\n".join(bits)


def p_hero_from_prompt(akey, hero_prompt):
    """Claude превращает описание героя из ролика в героя библиотеки (имя, цвета, одежда)."""
    sysmsg = ("You convert a character description into a cartoon hero profile. Return ONLY JSON: "
              '{"name": str (a short first name in Russian), "base": one of hero old kid woman, "hair": one of %s, '
              '"jacket": one of %s, "pants": one of %s, "skin": one of %s, "hair_style": one of %s, "hat": one of %s, '
              '"glasses": bool, "beard": bool, "scarf": bool}.' % (
                  list(HERO_COLORS), list(HERO_CLOTHES), list(HERO_CLOTHES), list(HERO_SKIN), list(HERO_HAIR), list(HERO_HATS)))
    d = parse_json_text(claude_text(akey, sysmsg, "Character: " + hero_prompt, 500, "герой из ролика"))
    d["main"] = True
    return p_hero(d)


def p_niche_builder(akey, text, lang_name):
    keys = list(INFO_STYLES)
    sysmsg = (
        "You are a YouTube growth strategist and art director for faceless narrated videos made with the NBS StoryVideo software. "
        "A creator describes their niche. Build a setup for it. Return ONLY valid JSON, no markdown:\n"
        '{"name": str (short niche name in Russian, max 40 chars), "audience": str (who watches, Russian, one sentence), '
        '"tone": str (voice and tone of the videos, Russian, one sentence), "brand": str (a channel name idea, max 24 chars), '
        '"style": one of %s, "mood": one of %s, "tempo": int from -10 to 10, "capmode": one of karaoke block sub cine, '
        '"art_style": str (English, 40-70 words: reusable image style spec, medium, outlines, palette, lighting), '
        '"art_hero": str (English, 20-40 words: look of the main recurring hero), '
        '"heroes": [3 or 4 items {"name": str (first name, Russian), "base": one of hero old kid woman, "hair": one of %s, '
        '"jacket": one of %s, "pants": one of %s, "skin": one of %s, "hair_style": one of %s, "hat": one of %s, '
        '"glasses": bool, "beard": bool, "scarf": bool, "main": bool}] (exactly one main hero), '
        '"ideas": [10 items {"title": str, "topic": str (2-3 sentences in %s: situation, hero, conflict, twist)}], '
        '"tips": [3 short growth tips for this niche in Russian]}.\n'
        'Pick "style" "art" only for documentary or realistic illustrated niches; flat, comic, warm, noir, night, stick for others.' % (
            keys, list(MOODS), list(HERO_COLORS), list(HERO_CLOTHES), list(HERO_CLOTHES), list(HERO_SKIN), list(HERO_HAIR),
            list(HERO_HATS), lang_name))
    d = parse_json_text(claude_text(akey, sysmsg, "Creator's niche description: " + text, 7000, "своя ниша"))
    heroes = []
    for h in (d.get("heroes") or [])[:5]:
        if isinstance(h, dict) and str(h.get("name") or "").strip():
            try:
                heroes.append(p_hero(h))
            except Exception:
                continue
    if heroes and not any(h["main"] for h in heroes):
        heroes[0]["main"] = True
    style = d.get("style") if d.get("style") in INFO_STYLES else "flat"
    ideas = []
    for it in (d.get("ideas") or [])[:12]:
        if isinstance(it, dict) and str(it.get("topic") or "").strip():
            ideas.append({"id": uuid.uuid4().hex[:8], "title": str(it.get("title") or "Идея")[:80],
                          "topic": str(it["topic"]).strip()[:900], "pack": "", "n": 14})
    return {"name": str(d.get("name") or text[:40])[:40], "audience": str(d.get("audience") or "")[:200],
            "tone": str(d.get("tone") or "")[:200], "brand": str(d.get("brand") or "")[:24], "style": style,
            "mood": d.get("mood") if d.get("mood") in MOODS else "Обычный",
            "tempo": max(-10, min(10, int(d.get("tempo") or 0))) if str(d.get("tempo") or "0").lstrip("-").isdigit() else 0,
            "capmode": d.get("capmode") if d.get("capmode") in ("karaoke", "block", "sub", "cine") else "karaoke",
            "art_style": str(d.get("art_style") or ART_DEFAULT_STYLE)[:700], "art_hero": str(d.get("art_hero") or "")[:500],
            "heroes": heroes, "templates": ideas, "tips": [str(x)[:200] for x in (d.get("tips") or [])][:3]}


def p_package(akey, title, summary, lang_name, ctx=""):
    sysmsg = ("You are a short-video packaging expert for YouTube Shorts, TikTok and Instagram Reels. All text is in %s. "
              "Return ONLY valid JSON: "
              '{"titles": [5 strings, max 70 chars, concrete, with curiosity, no clickbait lies], "description": str (max 700 chars, '
              'first line is the hook, then 2-3 lines, then a call to subscribe), "hashtags": {"youtube": [6-8 strings], '
              '"tiktok": [5-7 strings], "reels": [6-9 strings]} (each starts with #), "caption_short": str (max 140 chars for TikTok or Reels), '
              '"pinned_comment": str (a question that starts a discussion), "cover_texts": [3 strings, 2-4 words, uppercase, big and bold]}.' % lang_name)
    user = "Video title: %s\nSummary / narration:\n%s\n%s" % (title, summary[:3500], ctx)
    d = parse_json_text(claude_text(akey, sysmsg, user, 2500, "упаковка"))
    hs = d.get("hashtags") if isinstance(d.get("hashtags"), dict) else {}

    def tags(k):
        out = []
        for x in hs.get(k) or []:
            x = str(x).strip().replace(" ", "")
            if x:
                out.append(x if x.startswith("#") else "#" + x)
        return out[:10]
    return {"titles": [str(x)[:90] for x in (d.get("titles") or [])][:5], "description": str(d.get("description") or "")[:900],
            "hashtags": {"youtube": tags("youtube"), "tiktok": tags("tiktok"), "reels": tags("reels")},
            "caption_short": str(d.get("caption_short") or "")[:160], "pinned_comment": str(d.get("pinned_comment") or "")[:300],
            "cover_texts": [str(x)[:40].upper() for x in (d.get("cover_texts") or [])][:3]}


def p_package_text(pk):
    lines = ["ЗАГОЛОВКИ (выберите один)"]
    lines += ["%d. %s" % (i, t) for i, t in enumerate(pk["titles"], 1)]
    lines += ["", "ОПИСАНИЕ", pk["description"], "", "ХЭШТЕГИ YOUTUBE SHORTS", " ".join(pk["hashtags"]["youtube"]),
              "", "TIKTOK: подпись и хэштеги", pk["caption_short"], " ".join(pk["hashtags"]["tiktok"]),
              "", "INSTAGRAM REELS: подпись и хэштеги", pk["caption_short"], " ".join(pk["hashtags"]["reels"]),
              "", "ЗАКРЕПЛЁННЫЙ КОММЕНТАРИЙ", pk["pinned_comment"], "", "ТЕКСТ НА ОБЛОЖКУ"]
    lines += ["- " + t for t in pk["cover_texts"]]
    return "\n".join(lines)


# ---------------------------------------------------------------- обложки
def p_cover(base, text, variant, brand):
    from PIL import Image, ImageDraw
    W, H = base.size
    im = base.convert("RGB").copy()
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    text = (text or "").strip().upper() or "СМОТРИ"

    def fit(txt, maxw, maxh, start):
        probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
        size = int(start)
        while size > 20:
            f = info_font(size)
            lines, cur = [], ""
            for w in txt.split():
                t = (cur + " " + w).strip()
                if probe.textlength(t, font=f) <= maxw:
                    cur = t
                else:
                    if cur:
                        lines.append(cur)
                    cur = w
            if cur:
                lines.append(cur)
            lh = size * 1.12
            if len(lines) * lh <= maxh and all(probe.textlength(x, font=f) <= maxw for x in lines):
                return f, lines, lh, size
            size = int(size * 0.92)
        return info_font(20), [txt], 24, 20
    m = int(W * 0.06)
    if variant == 0:                       # жёлтый крупный текст сверху слева на затемнении
        for y in range(int(H * 0.62)):
            a = int(200 * (1 - y / (H * 0.62)))
            od.line([(0, y), (W, y)], fill=(0, 0, 0, a))
        f, lines, lh, size = fit(text, W - 2 * m, H * 0.46, H * 0.16)
        im = Image.alpha_composite(im.convert("RGBA"), ov)
        d = ImageDraw.Draw(im)
        y = m
        for ln in lines:
            d.text((m, y), ln, font=f, fill=(255, 210, 0, 255), stroke_width=max(3, size // 10), stroke_fill=(0, 0, 0, 255))
            y += lh
    elif variant == 1:                     # белый текст на красной ленте по центру
        f, lines, lh, size = fit(text, W - 2 * m, H * 0.34, H * 0.13)
        bh = int(len(lines) * lh + size * 0.7)
        y0 = int(H * 0.5 - bh / 2)
        od.rectangle([0, y0, W, y0 + bh], fill=(214, 40, 40, 235))
        im = Image.alpha_composite(im.convert("RGBA"), ov)
        d = ImageDraw.Draw(im)
        y = y0 + size * 0.35
        for ln in lines:
            tw = d.textlength(ln, font=f)
            d.text(((W - tw) / 2, y), ln, font=f, fill=(255, 255, 255, 255), stroke_width=max(2, size // 16), stroke_fill=(0, 0, 0, 255))
            y += lh
    else:                                  # белый текст на тёмной панели снизу, первое слово золотое
        ph = int(H * 0.36)
        od.rectangle([0, H - ph, W, H], fill=(8, 8, 10, 215))
        od.rectangle([0, H - ph, W, H - ph + max(4, H // 120)], fill=(212, 175, 55, 255))
        f, lines, lh, size = fit(text, W - 2 * m, ph - 2 * m * 0.6, H * 0.12)
        im = Image.alpha_composite(im.convert("RGBA"), ov)
        d = ImageDraw.Draw(im)
        y = H - ph + m * 0.6
        first = True
        for ln in lines:
            d.text((m, y), ln, font=f, fill=(212, 175, 55, 255) if first else (255, 255, 255, 255),
                   stroke_width=max(2, size // 20), stroke_fill=(0, 0, 0, 255))
            first = False
            y += lh
    d = ImageDraw.Draw(im)
    if brand:
        bf = info_font(max(18, int(H * 0.03)), heavy=False)
        tw = d.textlength(brand, font=bf)
        d.text((W - tw - m * 0.6, H - m * 0.4 - bf.size) if variant != 2 else (W - tw - m * 0.6, m * 0.4), brand, font=bf,
               fill=(255, 255, 255, 190), stroke_width=2, stroke_fill=(0, 0, 0, 200))
    return im.convert("RGB")


def p_gradient(W, H, c1=(20, 28, 54), c2=(70, 24, 36)):
    from PIL import Image
    im = Image.new("RGB", (W, H))
    px_ = im.load()
    for y in range(H):
        t = y / float(max(1, H - 1))
        col = tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3))
        for x in range(W):
            px_[x, y] = col
    return im


# ================================================================ методы App
class PM:
    # ---- общие диалоги
    def p_ask(self, title, prompt, default="", multiline=False, height=4):
        dlg = tk.Toplevel(self)
        dlg.title(title)
        dlg.configure(bg=CARD)
        dlg.transient(self)
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(22), pady=px(18))
        lbl(box, title, FN.h2).pack(anchor="w")
        lbl(box, prompt, FN.small, MUTED, wraplength=px(480), justify="left").pack(anchor="w", pady=(px(2), px(8)))
        if multiline:
            e = make_text(box, height)
            e.configure(width=60)
            e.pack(fill="x")
            e.insert("1.0", default)
        else:
            e = make_entry(box)
            e.configure(width=60)
            e.pack(fill="x", ipady=px(5))
            e.insert(0, default)
        res = {"v": None}

        def ok():
            res["v"] = (e.get("1.0", "end") if multiline else e.get()).strip()
            dlg.destroy()
        row = tk.Frame(box, bg=CARD)
        row.pack(fill="x", pady=(px(12), 0))
        RBtn(row, "Готово", ok, variant="primary", height=36, pad=16).pack(side="left")
        RBtn(row, "Отмена", dlg.destroy, variant="ghost", height=36, pad=14).pack(side="left", padx=px(8))
        dlg.update_idletasks()
        dlg.geometry("+%d+%d" % (self.winfo_rootx() + px(200), self.winfo_rooty() + px(140)))
        try:
            dlg.grab_set()
        except tk.TclError:
            pass
        e.focus_set()
        self.wait_window(dlg)
        return res["v"]

    def p_bg(self, work, done, btn=None):
        """Фоновая работа, при которой done(результат, ошибка) вызывается всегда."""
        def w():
            try:
                return ("ok", work())
            except Exception as ex:
                return ("err", ex)

        def d(r):
            if r[0] == "err":
                self.write_log("ОШИБКА: %s" % r[1])
                done(None, r[1])
            else:
                done(r[1], None)
        self.bg(w, d, btn)

    # ---- данные ниш
    def pn_data(self):
        if not hasattr(self, "_pn"):
            self._pn = p_load("niches.json", {"active": "", "list": []})
            self._pn.setdefault("list", [])
            self._pn.setdefault("active", "")
        return self._pn

    def pn_store(self):
        p_save("niches.json", self.pn_data())

    def pn_active(self):
        d = self.pn_data()
        return next((n for n in d["list"] if n["id"] == d["active"]), None)

    def pn_by_id(self, nid):
        return next((n for n in self.pn_data()["list"] if n["id"] == nid), None)

    def pn_new(self, **kw):
        n = {"id": uuid.uuid4().hex[:8], "name": "Моя ниша", "about": "", "audience": "", "tone": "", "brand": "",
             "lang": self.info_lang.get(), "style": "flat", "mood": "Обычный", "tempo": 0, "capmode": "karaoke",
             "art_style": ART_DEFAULT_STYLE, "art_hero": "", "heroes": [], "packs": [], "templates": [], "tips": [],
             "created": time.strftime("%Y-%m-%d")}
        n.update(kw)
        self.pn_data()["list"].append(n)
        return n

    def pn_sync_heroes(self):
        """Герои, которых пользователь правил в окне «Мои герои», запоминаются в активной нише."""
        n = self.pn_active()
        if n is not None:
            cur = load_heroes()
            if cur:
                n["heroes"] = cur

    def pn_set_heroes(self, heroes):
        """Кладёт героев ниши в общую библиотеку, а старых сохраняет в резервную копию."""
        try:
            old = load_heroes()
            if old and old != heroes:
                (p_dir() / ("heroes_backup_%s.json" % time.strftime("%Y%m%d_%H%M%S"))).write_text(
                    json.dumps(old, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
        save_heroes(heroes)
        register_cast(heroes)

    def pn_activate(self, n, pack=None, tpl=None):
        prev = self.pn_active()
        if prev is not None and prev["id"] != n["id"]:
            self.pn_sync_heroes()          # героев прежней ниши запоминаем до переключения
        self.pn_data()["active"] = n["id"]
        if n.get("heroes"):
            self.pn_set_heroes(n["heroes"])
        if pack is None and n.get("packs"):
            pack = next((p for p in n["packs"] if p["id"] == n.get("pack_active")), n["packs"][0])
        self.p_apply_to_info(n, pack, tpl)
        self.pn_store()
        self.p_refresh_ctx()

    def p_apply_to_info(self, n, pack=None, tpl=None):
        src = {"style": n.get("style", "flat"), "art_style": n.get("art_style"), "art_hero": n.get("art_hero"),
               "capmode": n.get("capmode"), "mood": n.get("mood"), "tempo": n.get("tempo")}
        if pack:
            src.update({k: v for k, v in pack.items() if v not in (None, "")})
        lang = n.get("lang")
        if lang in LANGS:
            self.info_lang.set(lang)
            self.info_lang_cb.set(lang)
            self.info_on_lang()
        if n.get("brand"):
            self.info_brand.delete(0, "end")
            self.info_brand.insert(0, n["brand"])
        key = src.get("style") if src.get("style") in INFO_STYLES else "flat"
        self.info_style.set(key)
        self.info_style_cb.set(INFO_STYLES[key]["name"])
        self.info_on_style()
        if src.get("art_style"):
            self.set_text(self.art_style_txt, src["art_style"])
        if src.get("art_hero") is not None:
            self.set_text(self.art_hero_txt, src.get("art_hero") or "")
        if src.get("capmode") in ("karaoke", "block", "sub", "cine"):
            self.info_capmode.set(src["capmode"])
        if src.get("trans") in INFO_TRANS:
            self.info_trans.set(src["trans"])
            self.info_trans_cb.set(INFO_TRANS[src["trans"]])
        if src.get("size") in INFO_SIZES:
            self.info_size.set(src["size"])
        if src.get("mood") in MOODS:
            self.info_mood.set(src["mood"])
        try:
            self.info_tempo.set(int(src.get("tempo") or 0))
        except (TypeError, ValueError):
            pass
        if tpl:
            self.set_text(self.info_topic, tpl.get("topic", ""))
            try:
                self.info_n.set(int(tpl.get("n") or 14))
            except (TypeError, ValueError):
                pass
        self.extra_hint = p_extra_hint(n, pack)
        if self.info:
            self.art_sync()

    # ---- построение страницы
    def build_premium(self, page):
        page.columnconfigure(1, weight=1)
        page.rowconfigure(0, weight=1)
        self.pm_hist = []
        self.pm_pending = []
        self.pm_typing = False
        self.pm_plan = None
        self.pm_frames = {}
        side = card(page)
        side.grid(row=0, column=0, sticky="ns", padx=(px(24), px(12)), pady=(px(20), px(12)))
        si = tk.Frame(side, bg=CARD)
        si.pack(padx=px(12), pady=px(14))
        lbl(si, "ПРЕМИУМ", FN.h3, ACCENT).pack(anchor="w", pady=(0, px(8)))
        self.pm_nav = {}
        for key, title in (("brain", "ИИ-мозг (чат)"), ("niches", "Мои ниши"), ("catalog", "Каталог тем"),
                           ("sets", "Наборы героев"), ("series", "Серии"), ("pack", "Упаковка и обложки"),
                           ("money", "Монетизация"), ("learn", "Обучение и поддержка")):
            b = RBtn(si, title, lambda k=key: self.p_show(k), variant="tab_off", height=36, pad=12, font=FN.small_b)
            b.pack(fill="x", pady=(0, px(3)))
            self.pm_nav[key] = b
        body = tk.Frame(page, bg=BG)
        body.grid(row=0, column=1, sticky="nsew", padx=(0, px(24)), pady=(px(20), px(12)))
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        for key in self.pm_nav:
            f = tk.Frame(body, bg=BG)
            f.grid(row=0, column=0, sticky="nsew")
            self.pm_frames[key] = f
        self.p_build_brain(self.pm_frames["brain"])
        self.p_build_niches(self.pm_frames["niches"])
        self.p_build_catalog(self.pm_frames["catalog"])
        self.p_build_sets(self.pm_frames["sets"])
        self.p_build_series(self.pm_frames["series"])
        self.p_build_pack(self.pm_frames["pack"])
        self.p_build_money(self.pm_frames["money"])
        self.p_build_learn(self.pm_frames["learn"])
        lbl(si, "", FN.small).pack(pady=(px(6), 0))
        orow = tk.Frame(si, bg=CARD)
        orow.pack(anchor="w", pady=(px(4), 0))
        self.of_on = tk.BooleanVar(value=bool(p_load("state.json", {}).get("office", True)))
        Toggle(orow, self.of_on).pack(side="left")
        lbl(orow, " ИИ-офис при работе", FN.small, MUTED).pack(side="left")
        self.of_on.trace_add("write", lambda *a: self.of_save())
        self.office_build()
        self.p_show("brain")

    def of_save(self):
        st = p_load("state.json", {})
        st["office"] = bool(self.of_on.get())
        p_save("state.json", st)

    def p_show(self, key):
        if key == "niches":
            self.pn_sync_heroes()
            self.pn_refresh()
        if key == "money":
            self.pm_refresh()
        if key == "series" and not self.pm_topic.get("1.0", "end").strip():
            self.set_text(self.pm_topic, self.info_topic.get("1.0", "end").strip())
        self.pm_frames[key].tkraise()
        for k, b in self.pm_nav.items():
            b.configure(variant="tab_on" if k == key else "tab_off")

    def p_lb(self, parent, width, height):
        return tk.Listbox(parent, width=width, height=height, bg=FIELD, fg=TEXT, bd=0, highlightthickness=1,
                          highlightbackground=BORDER, selectbackground=ACCENT, selectforeground=ON_ACCENT,
                          font=FN.base, exportselection=False, activestyle="none")

    # ================================================================ ИИ-мозг (чат)
    def p_build_brain(self, f):
        f.columnconfigure(0, weight=1)
        f.rowconfigure(1, weight=1)
        top = tk.Frame(f, bg=BG)
        top.grid(row=0, column=0, sticky="ew")
        self.mascot_build(top)
        lbl(top, "ИИ-мозг NBS SOFT ПРЕМИУМ", FN.h2).pack(side="left")
        self.pm_ctx_lbl = lbl(top, "", FN.small, MUTED)
        self.pm_ctx_lbl.pack(side="right")
        c = card(f)
        c.grid(row=1, column=0, sticky="nsew", pady=(px(8), px(8)))
        c.columnconfigure(0, weight=1)
        c.rowconfigure(0, weight=1)
        self.pm_chat = tk.Text(c, bg=CARD, fg=TEXT, relief="flat", bd=0, highlightthickness=0, font=FN.base,
                               padx=px(16), pady=px(12), wrap="word", state="disabled", cursor="arrow", spacing3=px(2),
                               selectbackground=ACCENT, selectforeground=ON_ACCENT)
        sb = tk.Scrollbar(c, command=self.pm_chat.yview)
        self.pm_chat.configure(yscrollcommand=sb.set)
        self.pm_chat.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.pm_chat.tag_configure("who_ai", foreground=ACCENT, font=FN.small_b, spacing1=px(6))
        self.pm_chat.tag_configure("who_me", foreground=MUTED, font=FN.small_b, spacing1=px(6))
        self.pm_chat.tag_configure("ai", foreground=TEXT, lmargin1=px(2), lmargin2=px(2))
        self.pm_chat.tag_configure("me", foreground=GOLD_TXT)
        self.pm_think = lbl(f, "", FN.small, ACCENT_H)
        self.pm_think.grid(row=2, column=0, sticky="w")
        qa = tk.Frame(f, bg=BG)
        qa.grid(row=3, column=0, sticky="ew", pady=(px(2), px(6)))
        acts = (("Ссылка / файл ролика", self.p_ref_dialog), ("Идеи роликов", lambda: self.p_quick("ideas")),
                ("Улучшить мой сценарий", lambda: self.p_quick("improve")), ("План на неделю", lambda: self.p_quick("week")),
                ("Путь к монетизации", lambda: self.p_quick("money")), ("Мотивация", lambda: self.p_quick("motiv")),
                ("Сценарий в «Инфо»", self.p_go_script))
        for i, (t, cmd) in enumerate(acts):
            RBtn(qa, t, cmd, variant="secondary" if i in (0, 6) else "ghost", height=32, pad=12, font=FN.small_b).pack(
                side="left", padx=(0, px(6)))
        inp = tk.Frame(f, bg=BG)
        inp.grid(row=4, column=0, sticky="ew")
        inp.columnconfigure(0, weight=1)
        self.pm_in = make_text(inp, 3)
        self.pm_in.grid(row=0, column=0, sticky="ew")
        self.pm_in.bind("<Return>", lambda e: (self.p_send(), "break")[1])
        self.pm_in.bind("<Shift-Return>", lambda e: None)
        self.pm_send_btn = RBtn(inp, "Отправить", self.p_send, variant="primary", height=44, pad=20, font=FN.bold)
        self.pm_send_btn.grid(row=0, column=1, padx=(px(10), 0), sticky="s")
        self.p_refresh_ctx()

    def p_refresh_ctx(self):
        n = self.pn_active()
        if hasattr(self, "pm_ctx_lbl"):
            self.pm_ctx_lbl.configure(text=("Ниша: " + n["name"]) if n else "Ниша ещё не выбрана")

    def p_say(self, who, text, animate=False):
        self.pm_pending.append((who, p_clean(text) if who == "ai" else text, animate))
        if not self.pm_typing:
            self.p_pump()

    def p_pump(self):
        if not self.pm_pending:
            self.pm_typing = False
            return
        self.pm_typing = True
        who, text, anim = self.pm_pending.pop(0)
        t = self.pm_chat
        try:
            t.configure(state="normal")
            t.insert("end", ("Вы" if who == "me" else "ИИ-мозг") + "\n", ("who_" + who,))
            if not anim:
                t.insert("end", text + "\n\n", (who,))
                t.configure(state="disabled")
                t.see("end")
                self.p_pump()
                return
            pos = [0]

            def step():
                try:
                    n = min(len(text), pos[0] + 4)
                    t.configure(state="normal")
                    t.insert("end", text[pos[0]:n], (who,))
                    pos[0] = n
                    if n >= len(text):
                        t.insert("end", "\n\n", (who,))
                        t.configure(state="disabled")
                        t.see("end")
                        self.p_pump()
                        return
                    t.configure(state="disabled")
                    t.see("end")
                    self.after(14, step)
                except tk.TclError:
                    self.pm_typing = False
            step()
        except tk.TclError:
            self.pm_typing = False

    def premium_start(self):
        """Первое, что видит клиент: ИИ-мозг здоровается, каждый день другим текстом."""
        if getattr(self, "_pm_greeted", False):
            return
        self._pm_greeted = True
        self.p_show("brain")
        g, mot = p_greeting()
        n = self.pn_active()
        txt = g + "\n\nМысль дня: " + mot
        if n:
            txt += "\n\nТвоя ниша: %s. Скажи, какое видео делаем сегодня, или нажми «Идеи роликов». Могу также разобрать ролик по ссылке и подготовить под него рисовку и сценарий." % n["name"]
            st = p_load("state.json", {})
            done = (st.get("tasks") or {}).get(time.strftime("%Y-%m-%d"), [])
            if len(done) < len(D.DAILY_TASKS):
                left = [t for i, t in enumerate(D.DAILY_TASKS) if i not in done]
                txt += "\n\nСегодня ещё в плане: " + left[0].lower() + "."
        else:
            txt += ("\n\nДавай начнём с главного: напиши свою нишу, то есть о чём будут твои видео и для кого. Например: «Истории о выживании "
                    "для семей, зритель из Казахстана» или «Загадки и расследования для подростков». Я подстрою героев, рисовку, сценарии "
                    "и шаблоны под тебя. Потом пришли ссылку на ролик-образец или загрузи файл, и я сделаю под него шаблон и сценарий.")
        self.mc_wave_until = time.time() + 4.0
        self.p_say("ai", txt, animate=True)

    def p_send(self):
        text = self.pm_in.get("1.0", "end").strip()
        if not text:
            return
        self.pm_in.delete("1.0", "end")
        self.p_say("me", text)
        self.p_route(text)

    def p_need_key(self):
        if not self.akey.get().strip():
            self.p_say("ai", "Чтобы я мог думать, вставьте ключ Anthropic в окне «Ключи API» (кнопка вверху справа). Это тот же ключ, который пишет сценарии.")
            return False
        return True

    def p_route(self, text):
        if not self.p_need_key():
            return
        m = re.search(r"https?://\S+", text)
        if m:
            self.p_ref_flow(m.group(0).rstrip(".,)»"))
            return
        if not self.pn_active():
            if len(text.split()) < 2:
                self.p_say("ai", "Опиши нишу подробнее, хотя бы одной фразой: о чём видео и для кого. Например: «Истории о выживании для семей».")
                return
            self.p_make_niche(text)
            return
        self.p_ask_ai(text)

    def p_system(self):
        n = self.pn_active()
        mon = p_load("state.json", {}).get("mon") or {}
        info = ""
        if self.info and self.info.get("scenes"):
            info = "Current project in the editor: title '%s', %d scenes." % (self.info.get("title", ""), len(self.info["scenes"]))
        return ("You are the AI brain of NBS SOFT PREMIUM: a producer, script doctor and growth coach inside software that makes faceless "
                "narrated videos (2D infographics and AI illustrations) for YouTube Shorts, TikTok and Reels. Answer in Russian (in Kazakh "
                "if the user writes Kazakh). Be concrete and practical, usually under 220 words, short paragraphs or a numbered list, no "
                "markdown headers, no bold. Give ready-to-use wording (hooks, titles) when asked. Be honest: never promise views, "
                "income or monetization dates; say it depends on the niche, quality and consistency. When relevant remind that platforms "
                "dislike mass-produced repetitive content without original value, so each video needs its own story and angle. "
                "Encourage the user warmly, but with facts.\n" + p_niche_ctx(n) + "\n" + info +
                ("\nMonetization progress: " + json.dumps(mon, ensure_ascii=False) if mon else ""))

    def p_ask_ai(self, prompt, shown=None):
        akey = self.akey.get().strip()
        self.pm_hist.append({"who": "me", "text": prompt})
        hist = p_norm_history(self.pm_hist[-12:])
        sysmsg = self.p_system()
        self.pm_think.configure(text="ИИ-мозг думает…")

        def work():
            return p_chat_call(akey, sysmsg, hist)

        def done(r, err):
            self.pm_think.configure(text="")
            if err:
                self.p_say("ai", "Не получилось ответить: %s" % err)
                return
            self.pm_hist.append({"who": "ai", "text": r})
            self.p_say("ai", r)
            self.refresh_costs()
        self.p_bg(work, done, self.pm_send_btn)

    def p_quick(self, kind):
        if not self.p_need_key():
            return
        n = self.pn_active()
        if kind == "improve":
            if not (self.info and self.info.get("scenes")):
                self.p_say("ai", "Сначала напишите сценарий: кнопка «Сценарий в «Инфо»», и я его разберу.")
                return
            lines = ["%d. %s" % (i, (s.get("narration") or "")[:200]) for i, s in enumerate(self.info["scenes"][:40], 1)]
            prompt = ("Разбери мой сценарий. Название: %s.\n%s\n\nСкажи: 1) что слабое в начале и как усилить первую фразу (дай переписанный вариант), "
                      "2) где зритель может уйти и как удержать, 3) что улучшить в середине и в конце, 4) какие кадры и камеру усилить, "
                      "5) лучшее название и текст на обложку." % (self.info.get("title", ""), "\n".join(lines)))
            shown = "Разбери мой сценарий и скажи, как сделать лучше."
        elif kind == "ideas":
            prompt = "Предложи 7 идей роликов для моей ниши на эту неделю. Для каждой дай: цепляющее название, первую фразу и чем зритель удержится до конца."
            shown = "Идеи роликов на неделю"
        elif kind == "week":
            prompt = "Составь мне план публикаций на 7 дней: что за ролик в какой день, на какой площадке, в какое время, и что анализировать."
            shown = "План на неделю"
        elif kind == "money":
            prompt = ("Составь мне конкретный план выхода на монетизацию с моими цифрами (если их нет, предположи, что я начинаю с нуля): "
                      "этапы по неделям, сколько роликов, что считать успехом, как не бросить. Без обещаний сроков.")
            shown = "Путь к монетизации"
        else:
            prompt = "Дай мне короткую честную мотивацию на сегодня с учётом того, что я делаю канал с помощью ИИ-роликов. Без пустых обещаний."
            shown = "Мотивация"
        self.p_say("me", shown)
        self.p_ask_ai(prompt)

    def p_go_script(self):
        if not self.info_topic.get("1.0", "end").strip():
            self.p_say("ai", "В поле «О чём видео» пока пусто. Выберите тему в «Каталоге тем», в «Моих нишах» или пришлите ссылку на ролик.")
            return
        self.show_page("info")
        self.info_write()

    # ---- ниша из слов пользователя
    def p_make_niche(self, text):
        akey = self.akey.get().strip()
        lang = self.info_lang.get()
        lang_name = LANGS.get(lang, next(iter(LANGS.values())))[0]
        self.p_say("ai", "Понял. Подстраиваю программу под твою нишу: герои, рисовка, тон сценариев, 10 стартовых идей…")
        self.pm_think.configure(text="ИИ-мозг настраивает нишу…")

        def work():
            return p_niche_builder(akey, text, lang_name)

        def done(d, err):
            self.pm_think.configure(text="")
            if err:
                self.p_say("ai", "Не получилось настроить нишу: %s\nПопробуй описать её другими словами." % err)
                return
            d["about"] = text
            d["lang"] = lang
            tips = d.pop("tips", [])
            n = self.pn_new(**d)
            n["tips"] = tips
            self.pn_activate(n, None, n["templates"][0] if n["templates"] else None)
            heroes = ", ".join(h["name"] for h in n["heroes"]) or "—"
            msg = ("Готово! Ниша «%s» создана и сохранена во вкладке «Мои ниши».\n\n"
                   "Аудитория: %s\nТон: %s\nГерои (сохранены навсегда): %s\nРисовка: %s\n\n"
                   "Подготовил %d идей роликов, первая уже подставлена в «Инфо».\n" % (
                       n["name"], n["audience"], n["tone"], heroes, INFO_STYLES[n["style"]]["name"], len(n["templates"])))
            if tips:
                msg += "\nСовет для старта:\n" + "\n".join("• " + t for t in tips) + "\n"
            msg += ("\nТеперь скажи, какие видео хочешь делать. Пришли ссылку на ролик-образец (или нажми «Ссылка / файл ролика»), "
                    "и я подготовлю под него шаблон, рисовку и готовый сценарий. Или нажми «Идеи роликов».")
            self.p_say("ai", msg)
            self.p_refresh_ctx()
        self.p_bg(work, done, self.pm_send_btn)

    # ---- ролик-образец
    def p_ref_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Ролик-образец")
        dlg.configure(bg=CARD)
        dlg.transient(self)
        box = tk.Frame(dlg, bg=CARD)
        box.pack(padx=px(22), pady=px(18))
        lbl(box, "Ролик-образец", FN.h2).pack(anchor="w")
        lbl(box, "Вставьте ссылку на ролик (YouTube и другие) или выберите файл. ИИ посмотрит кадры, перенесёт рисовку и героя, "
                 "сохранит их в вашу нишу и напишет шаблон и сюжет.", FN.small, MUTED, wraplength=px(480), justify="left").pack(
            anchor="w", pady=(px(2), px(8)))
        e = make_entry(box)
        e.configure(width=60)
        e.pack(fill="x", ipady=px(5))

        def pick():
            fl = filedialog.askopenfilename(title="Ролик", parent=dlg, filetypes=[("Видео", "*.mp4 *.mov *.mkv *.webm *.avi"), ("Все файлы", "*.*")])
            if fl:
                e.delete(0, "end")
                e.insert(0, fl)

        def go():
            src = e.get().strip()
            dlg.destroy()
            if src:
                self.p_say("me", src)
                if self.p_need_key():
                    self.p_ref_flow(src)
        row = tk.Frame(box, bg=CARD)
        row.pack(fill="x", pady=(px(12), 0))
        RBtn(row, "Файл…", pick, variant="secondary", height=36, pad=14).pack(side="left")
        RBtn(row, "Изучить", go, variant="primary", height=36, pad=16).pack(side="left", padx=px(8))
        RBtn(row, "Отмена", dlg.destroy, variant="ghost", height=36, pad=14).pack(side="right")
        dlg.update_idletasks()
        dlg.geometry("+%d+%d" % (self.winfo_rootx() + px(200), self.winfo_rooty() + px(140)))

    def p_ref_flow(self, src):
        akey = self.akey.get().strip()
        lang_name = LANGS.get(self.info_lang.get(), next(iter(LANGS.values())))[0]
        self.p_say("ai", "Принял ролик. Смотрю кадры и слушаю, как он устроен. Это 1-3 минуты…")
        self.pm_think.configure(text="ИИ-мозг изучает ролик…")
        tmp = OUT_ROOT / "ref_tmp"

        def work():
            r = analyze_reference_video(akey, src, lang_name, tmp, self.log)
            hero = None
            if r.get("hero_prompt"):
                try:
                    hero = p_hero_from_prompt(akey, r["hero_prompt"])
                except Exception:
                    hero = None
            return r, hero

        def done(res, err):
            self.pm_think.configure(text="")
            if err:
                self.p_say("ai", "Не смог разобрать ролик: %s\nПроверь ссылку или загрузи файл." % err)
                return
            self.p_store_ref(res[0], res[1], src)
        self.p_bg(work, done, self.pm_send_btn)

    def p_store_ref(self, r, hero, src):
        n = self.pn_active() or self.pn_new(name="Моя ниша")
        if not self.pn_data()["active"]:
            self.pn_data()["active"] = n["id"]
        pack = {"id": uuid.uuid4().hex[:8], "name": r.get("style_name") or "Рисовка из ролика", "style": "art",
                "art_style": r["style_prompt"], "art_hero": r.get("hero_prompt", ""), "capmode": r.get("captions", "sub"),
                "trans": "fade", "size": "9:16 · 1080p" if r.get("format") == "9:16" else "16:9 · 1080p",
                "cams": r.get("cameras", []), "overlays": r.get("overlays", ""), "pace": r.get("pace", ""), "src": src[:300]}
        n["packs"].append(pack)
        n["pack_active"] = pack["id"]
        tpl = {"id": uuid.uuid4().hex[:8], "title": r.get("title") or "Сюжет по образцу", "topic": r.get("plot") or r.get("topic") or "",
               "pack": pack["id"], "n": 14}
        n["templates"].insert(0, tpl)
        if hero and not any(h.get("name") == hero["name"] for h in n["heroes"]):
            for h in n["heroes"]:
                h["main"] = False
            n["heroes"].append(hero)
        self.pn_activate(n, pack, tpl)
        self.p_refresh_ctx()
        msg = ("Готово. Разобрал ролик и сохранил в нишу «%s»:\n"
               "• пакет рисовки «%s» (стиль, субтитры, камера, размер)\n" % (n["name"], pack["name"]))
        if hero:
            msg += "• героя «%s» (сохранён навсегда)\n" % hero["name"]
        msg += "• шаблон сюжета «%s» (уже стоит в «Инфо»)\n\n" % tpl["title"]
        msg += "Сюжет в двух словах: %s\n\n" % (tpl["topic"][:320] + ("…" if len(tpl["topic"]) > 320 else ""))
        msg += ("Дальше: нажми «Сценарий в «Инфо»», и я напишу готовый сценарий с этой рисовкой и героями. Хочешь серию из нескольких "
                "частей, открой вкладку «Серии».")
        self.p_say("ai", msg)

    # ================================================================ Мои ниши
    def p_build_niches(self, f):
        f.columnconfigure(0, weight=1)
        f.rowconfigure(0, weight=1)
        sf = ScrollFrame(f)
        sf.grid(row=0, column=0, sticky="nsew")
        b = tk.Frame(sf.inner, bg=BG)
        b.pack(fill="both", expand=True)
        lbl(b, "Мои ниши", FN.h2).pack(anchor="w")
        lbl(b, "Здесь хранится всё про вашу нишу: герои, пакеты рисовки и анимации, шаблоны сюжетов. Всё сохраняется навсегда. "
               "Герои, которых вы правите в окне «Мои герои», запоминаются в активной нише автоматически.", FN.small, MUTED,
            wraplength=px(860), justify="left").pack(anchor="w", pady=(px(2), px(10)))
        top = tk.Frame(b, bg=BG)
        top.pack(fill="x")
        lc = card(top)
        lc.pack(side="left", anchor="n")
        li = tk.Frame(lc, bg=CARD)
        li.pack(padx=px(14), pady=px(10))
        self.pn_lb = self.p_lb(li, 30, 4)
        self.pn_lb.pack(side="left")
        self.pn_lb.bind("<<ListboxSelect>>", lambda e: self.pn_select())
        bl = tk.Frame(li, bg=CARD)
        bl.pack(side="left", padx=(px(10), 0), anchor="n")
        RBtn(bl, "Новая ниша (словами)", self.pn_new_dialog, variant="secondary", height=32, pad=12).pack(fill="x")
        RBtn(bl, "Сделать активной", self.pn_make_active, variant="primary", height=32, pad=12).pack(fill="x", pady=(px(3), 0))
        RBtn(bl, "Удалить нишу", self.pn_delete, variant="ghost", height=28, pad=12).pack(fill="x", pady=(px(3), 0))
        self.pn_msg = lbl(top, "", FN.small, GOOD, wraplength=px(300), justify="left")
        self.pn_msg.pack(side="left", padx=(px(14), 0))
        cols = tk.Frame(b, bg=BG)
        cols.pack(fill="x", pady=(px(10), px(10)))
        # герои
        c = card(cols)
        c.pack(side="left", anchor="n", padx=(0, px(10)))
        ci = tk.Frame(c, bg=CARD)
        ci.pack(padx=px(14), pady=px(12))
        lbl(ci, "Герои ниши", FN.bold).pack(anchor="w")
        self.pn_heroes_lb = self.p_lb(ci, 24, 7)
        self.pn_heroes_lb.pack(pady=(px(6), px(6)))
        RBtn(ci, "Редактор героев…", self.pn_heroes_edit, variant="secondary", height=32, pad=12).pack(fill="x")
        RBtn(ci, "Взять героев из «Инфо»", self.pn_heroes_pull, variant="ghost", height=30, pad=10).pack(fill="x", pady=(px(3), 0))
        # пакеты
        c = card(cols)
        c.pack(side="left", anchor="n", padx=(0, px(10)))
        ci = tk.Frame(c, bg=CARD)
        ci.pack(padx=px(14), pady=px(12))
        lbl(ci, "Пакеты рисовки и анимации", FN.bold).pack(anchor="w")
        self.pn_packs_lb = self.p_lb(ci, 28, 7)
        self.pn_packs_lb.pack(pady=(px(6), px(6)))
        RBtn(ci, "Применить пакет", self.pn_pack_apply, variant="primary", height=32, pad=12).pack(fill="x")
        RBtn(ci, "Из ролика (ссылка / файл)", self.p_ref_from_niches, variant="secondary", height=30, pad=10).pack(fill="x", pady=(px(3), 0))
        RBtn(ci, "Сохранить текущую рисовку из «Инфо»", self.pn_pack_from_info, variant="ghost", height=30, pad=10).pack(fill="x", pady=(px(3), 0))
        RBtn(ci, "Удалить пакет", self.pn_pack_delete, variant="ghost", height=28, pad=10).pack(fill="x", pady=(px(3), 0))
        # шаблоны
        c = card(cols)
        c.pack(side="left", anchor="n")
        ci = tk.Frame(c, bg=CARD)
        ci.pack(padx=px(14), pady=px(12))
        lbl(ci, "Шаблоны сюжетов", FN.bold).pack(anchor="w")
        self.pn_tpl_lb = self.p_lb(ci, 34, 7)
        self.pn_tpl_lb.pack(pady=(px(6), px(6)))
        RBtn(ci, "Сценарий по шаблону", self.pn_tpl_write, variant="primary", height=32, pad=12).pack(fill="x")
        RBtn(ci, "Подставить в «Инфо»", self.pn_tpl_apply, variant="secondary", height=30, pad=10).pack(fill="x", pady=(px(3), 0))
        RBtn(ci, "Свой шаблон…", self.pn_tpl_add, variant="ghost", height=30, pad=10).pack(fill="x", pady=(px(3), 0))
        RBtn(ci, "Удалить шаблон", self.pn_tpl_delete, variant="ghost", height=28, pad=10).pack(fill="x", pady=(px(3), 0))
        lbl(b, "Настройки ниши", FN.bold).pack(anchor="w", pady=(0, px(4)))
        fc = card(b)
        fc.pack(fill="x", pady=(0, px(10)))
        fi = tk.Frame(fc, bg=CARD)
        fi.pack(fill="x", padx=px(16), pady=px(12))
        self.pn_f = {}
        for key, title in (("name", "Название ниши"), ("audience", "Для кого"), ("tone", "Тон и подача"), ("brand", "Название канала для заставки")):
            lbl(fi, title, FN.small, MUTED).pack(anchor="w", pady=(px(4), px(2)))
            e = make_entry(fi)
            e.pack(fill="x", ipady=px(4))
            self.pn_f[key] = e
        lbl(fi, "О чём ниша (своими словами)", FN.small, MUTED).pack(anchor="w", pady=(px(6), px(2)))
        self.pn_f["about"] = make_text(fi, 2)
        self.pn_f["about"].pack(fill="x")
        r = tk.Frame(fi, bg=CARD)
        r.pack(fill="x", pady=(px(6), 0))
        c1 = tk.Frame(r, bg=CARD)
        c1.pack(side="left")
        lbl(c1, "Язык роликов", FN.small, MUTED).pack(anchor="w", pady=(0, px(2)))
        self.pn_lang = ttk.Combobox(c1, values=list(LANGS), state="readonly", width=16, style="Dark.TCombobox", font=FN.base)
        self.pn_lang.pack(anchor="w")
        c2 = tk.Frame(r, bg=CARD)
        c2.pack(side="left", padx=(px(10), 0))
        lbl(c2, "Стиль рисовки", FN.small, MUTED).pack(anchor="w", pady=(0, px(2)))
        self.pn_style = ttk.Combobox(c2, values=[v["name"] for v in INFO_STYLES.values()], state="readonly", width=34,
                                     style="Dark.TCombobox", font=FN.base)
        self.pn_style.pack(anchor="w")
        lbl(fi, "Рисовка для ИИ-картинок (английский)", FN.small, MUTED).pack(anchor="w", pady=(px(6), px(2)))
        self.pn_f["art_style"] = make_text(fi, 3)
        self.pn_f["art_style"].pack(fill="x")
        lbl(fi, "Главный герой для ИИ-картинок", FN.small, MUTED).pack(anchor="w", pady=(px(6), px(2)))
        self.pn_f["art_hero"] = make_text(fi, 2)
        self.pn_f["art_hero"].pack(fill="x")
        row = tk.Frame(fi, bg=CARD)
        row.pack(fill="x", pady=(px(10), 0))
        RBtn(row, "Сохранить", self.pn_commit_click, variant="primary", height=36, pad=16).pack(side="left")
        RBtn(row, "Применить в «Инфо»", self.pn_apply_click, variant="secondary", height=36, pad=14).pack(side="left", padx=px(8))
        self.pn_cur = None

    def pn_sel_niche(self):
        s = self.pn_lb.curselection()
        lst = self.pn_data()["list"]
        return lst[s[0]] if s and s[0] < len(lst) else None

    def pn_refresh(self, keep=None):
        d = self.pn_data()
        self.pn_lb.delete(0, "end")
        for n in d["list"]:
            self.pn_lb.insert("end", ("● " if n["id"] == d["active"] else "   ") + n["name"])
        if d["list"]:
            idx = next((i for i, n in enumerate(d["list"]) if n["id"] == (keep or d["active"])), 0)
            self.pn_lb.selection_clear(0, "end")
            self.pn_lb.selection_set(idx)
            self.pn_select(commit=False)
        else:
            self.pn_cur = None
            for k in ("name", "audience", "tone", "brand"):
                self.pn_f[k].delete(0, "end")
            for k in ("about", "art_style", "art_hero"):
                self.pn_f[k].delete("1.0", "end")
            for lb in (self.pn_heroes_lb, self.pn_packs_lb, self.pn_tpl_lb):
                lb.delete(0, "end")
            self.pn_msg.configure(text="Ниш пока нет. Напишите свою нишу в чате ИИ-мозга или нажмите «Новая ниша».", fg=MUTED)

    def pn_commit(self):
        n = self.pn_by_id(self.pn_cur) if self.pn_cur else None
        if not n:
            return
        for k in ("name", "audience", "tone", "brand"):
            n[k] = self.pn_f[k].get().strip()
        n["name"] = n["name"] or "Моя ниша"
        for k in ("about", "art_style", "art_hero"):
            n[k] = self.pn_f[k].get("1.0", "end").strip()
        if self.pn_lang.get() in LANGS:
            n["lang"] = self.pn_lang.get()
        n["style"] = next((k for k, v in INFO_STYLES.items() if v["name"] == self.pn_style.get()), n.get("style", "flat"))
        self.pn_store()

    def pn_select(self, commit=True):
        if commit:
            self.pn_commit()
        n = self.pn_sel_niche()
        if not n:
            return
        self.pn_cur = n["id"]
        for k in ("name", "audience", "tone", "brand"):
            self.pn_f[k].delete(0, "end")
            self.pn_f[k].insert(0, n.get(k, ""))
        for k in ("about", "art_style", "art_hero"):
            self.set_text(self.pn_f[k], n.get(k, ""))
        self.pn_lang.set(n.get("lang") if n.get("lang") in LANGS else "Русский")
        self.pn_style.set(INFO_STYLES.get(n.get("style"), INFO_STYLES["flat"])["name"])
        self.pn_heroes_lb.delete(0, "end")
        for h in n.get("heroes", []):
            self.pn_heroes_lb.insert("end", ("● " if h.get("main") else "   ") + h.get("name", ""))
        self.pn_packs_lb.delete(0, "end")
        for p in n.get("packs", []):
            self.pn_packs_lb.insert("end", ("● " if p["id"] == n.get("pack_active") else "   ") + p.get("name", ""))
        self.pn_tpl_lb.delete(0, "end")
        for t in n.get("templates", []):
            self.pn_tpl_lb.insert("end", t.get("title", ""))

    def pn_commit_click(self):
        self.pn_commit()
        self.pn_refresh(self.pn_cur)
        self.pn_msg.configure(text="Сохранено.", fg=GOOD)
        self.p_refresh_ctx()

    def pn_need(self):
        n = self.pn_by_id(self.pn_cur) if self.pn_cur else None
        if not n:
            messagebox.showinfo("Ниши", "Сначала создайте нишу: напишите её в чате ИИ-мозга или нажмите «Новая ниша».")
        return n

    def pn_apply_click(self):
        self.pn_commit()
        n = self.pn_need()
        if n:
            self.pn_activate(n)
            self.pn_refresh(n["id"])
            self.pn_msg.configure(text="Ниша применена в «Инфо»: язык, стиль, рисовка, герои и подсказки для сценария.", fg=GOOD)

    def pn_make_active(self):
        self.pn_apply_click()

    def pn_new_dialog(self):
        t = self.p_ask("Новая ниша", "Напишите своими словами, о чём будут видео и для кого. ИИ подберёт героев, рисовку и идеи.",
                       multiline=True)
        if not t:
            return
        self.pn_commit()
        self.p_show("brain")
        self.pm_hist = []
        self.p_say("me", t)
        if not self.p_need_key():
            return
        # новая ниша создаётся даже если активная уже есть
        akey = self.akey.get().strip()
        lang = self.info_lang.get()
        lang_name = LANGS.get(lang, next(iter(LANGS.values())))[0]
        self.p_say("ai", "Создаю новую нишу…")
        self.pm_think.configure(text="ИИ-мозг настраивает нишу…")

        def work():
            return p_niche_builder(akey, t, lang_name)

        def done(d, err):
            self.pm_think.configure(text="")
            if err:
                self.p_say("ai", "Не получилось: %s" % err)
                return
            d["about"] = t
            d["lang"] = lang
            tips = d.pop("tips", [])
            n = self.pn_new(**d)
            n["tips"] = tips
            self.pn_activate(n, None, n["templates"][0] if n["templates"] else None)
            self.p_say("ai", "Ниша «%s» создана и применена. Герои, рисовка и 10 идей сохранены во вкладке «Мои ниши». "
                             "Пришли ссылку на ролик-образец или нажми «Идеи роликов»." % n["name"])
            self.p_refresh_ctx()
        self.p_bg(work, done, self.pm_send_btn)

    def pn_delete(self):
        n = self.pn_need()
        if n and messagebox.askyesno("Удалить нишу", "Удалить нишу «%s» вместе с пакетами и шаблонами? Герои в библиотеке останутся." % n["name"]):
            d = self.pn_data()
            d["list"] = [x for x in d["list"] if x["id"] != n["id"]]
            if d["active"] == n["id"]:
                d["active"] = ""
            self.pn_cur = None
            self.pn_store()
            self.pn_refresh()
            self.p_refresh_ctx()

    def pn_heroes_edit(self):
        n = self.pn_need()
        if n:
            if n["id"] != self.pn_data()["active"]:
                self.pn_activate(n)
            self.info_heroes()
            self.pn_msg.configure(text="Закройте окно героев, изменения запомнятся в нише при следующем открытии вкладки.", fg=MUTED)

    def pn_heroes_pull(self):
        n = self.pn_need()
        if n:
            n["heroes"] = load_heroes()
            self.pn_store()
            self.pn_select(commit=False)
            self.pn_msg.configure(text="Герои из «Инфо» сохранены в нишу.", fg=GOOD)

    def pn_pack_sel(self, n):
        s = self.pn_packs_lb.curselection()
        return n["packs"][s[0]] if s and s[0] < len(n["packs"]) else None

    def pn_pack_apply(self):
        n = self.pn_need()
        if not n:
            return
        p = self.pn_pack_sel(n)
        if not p:
            messagebox.showinfo("Пакет", "Выберите пакет в списке.")
            return
        n["pack_active"] = p["id"]
        self.pn_activate(n, p)
        self.pn_select(commit=False)
        self.pn_msg.configure(text="Пакет «%s» применён в «Инфо»." % p["name"], fg=GOOD)

    def p_ref_from_niches(self):
        self.p_show("brain")
        self.p_ref_dialog()

    def pn_pack_from_info(self):
        n = self.pn_need()
        if not n:
            return
        name = self.p_ask("Пакет рисовки", "Название пакета (рисовка, субтитры, переходы, размер, голос):", "Мой пакет")
        if not name:
            return
        p = {"id": uuid.uuid4().hex[:8], "name": name[:40], "style": self.info_style.get(),
             "art_style": self.art_style_txt.get("1.0", "end").strip(), "art_hero": self.art_hero_txt.get("1.0", "end").strip(),
             "capmode": self.info_capmode.get(), "trans": self.info_trans.get(), "size": self.info_size.get(),
             "mood": self.info_mood.get(), "tempo": int(self.info_tempo.get()), "cams": [], "overlays": "", "pace": ""}
        n["packs"].append(p)
        n["pack_active"] = p["id"]
        self.pn_store()
        self.pn_select(commit=False)
        self.pn_msg.configure(text="Пакет «%s» сохранён." % name, fg=GOOD)

    def pn_pack_delete(self):
        n = self.pn_need()
        if n:
            p = self.pn_pack_sel(n)
            if p:
                n["packs"] = [x for x in n["packs"] if x["id"] != p["id"]]
                self.pn_store()
                self.pn_select(commit=False)

    def pn_tpl_sel(self, n):
        s = self.pn_tpl_lb.curselection()
        return n["templates"][s[0]] if s and s[0] < len(n["templates"]) else None

    def pn_tpl_apply(self, write=False):
        n = self.pn_need()
        if not n:
            return
        t = self.pn_tpl_sel(n)
        if not t:
            messagebox.showinfo("Шаблон", "Выберите шаблон в списке.")
            return
        pack = next((p for p in n["packs"] if p["id"] == t.get("pack")), None) or next(
            (p for p in n["packs"] if p["id"] == n.get("pack_active")), None)
        if self.pn_data()["active"] != n["id"]:
            self.pn_activate(n, pack, t)
        else:
            self.p_apply_to_info(n, pack, t)
        if write:
            if self.akey.get().strip():
                self.show_page("info")
                self.info_write()
            else:
                self.show_settings()
        else:
            self.pn_msg.configure(text="Шаблон «%s» подставлен в «Инфо»." % t["title"], fg=GOOD)

    def pn_tpl_write(self):
        self.pn_tpl_apply(write=True)

    def pn_tpl_add(self):
        n = self.pn_need()
        if not n:
            return
        title = self.p_ask("Шаблон сюжета", "Короткое название шаблона:", "Мой шаблон")
        if not title:
            return
        topic = self.p_ask("Шаблон сюжета", "О чём ролик: ситуация, герой, конфликт, чем кончается.", multiline=True, height=6)
        if topic:
            n["templates"].insert(0, {"id": uuid.uuid4().hex[:8], "title": title[:60], "topic": topic, "pack": n.get("pack_active", ""), "n": 14})
            self.pn_store()
            self.pn_select(commit=False)

    def pn_tpl_delete(self):
        n = self.pn_need()
        if n:
            t = self.pn_tpl_sel(n)
            if t:
                n["templates"] = [x for x in n["templates"] if x["id"] != t["id"]]
                self.pn_store()
                self.pn_select(commit=False)

    # ================================================================ Каталог тем
    def p_build_catalog(self, f):
        f.columnconfigure(1, weight=1)
        f.rowconfigure(2, weight=1)
        lbl(f, "Каталог тем", FN.h2).grid(row=0, column=0, columnspan=2, sticky="w")
        lbl(f, "42 готовые темы с настройками. Один клик: тема, стиль и число сцен ставятся в «Инфо».", FN.small, MUTED).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(px(2), px(8)))
        left = card(f)
        left.grid(row=2, column=0, sticky="ns", padx=(0, px(12)))
        li = tk.Frame(left, bg=CARD)
        li.pack(padx=px(12), pady=px(12))
        cats = ["Все темы"] + sorted({c[0] for c in D.CATALOG}, key=lambda x: [c[0] for c in D.CATALOG].index(x))
        self.cat_cb = ttk.Combobox(li, values=cats, state="readonly", width=30, style="Dark.TCombobox", font=FN.base)
        self.cat_cb.set(cats[0])
        self.cat_cb.pack(anchor="w", pady=(0, px(6)))
        self.cat_cb.bind("<<ComboboxSelected>>", lambda e: self.cat_fill())
        self.cat_lb = self.p_lb(li, 34, 20)
        self.cat_lb.pack()
        self.cat_lb.bind("<<ListboxSelect>>", lambda e: self.cat_show())
        right = card(f)
        right.grid(row=2, column=1, sticky="nsew")
        ri = tk.Frame(right, bg=CARD)
        ri.pack(fill="both", expand=True, padx=px(18), pady=px(14))
        self.cat_title = lbl(ri, "Выберите тему слева", FN.h2)
        self.cat_title.pack(anchor="w")
        self.cat_meta = lbl(ri, "", FN.small, MUTED)
        self.cat_meta.pack(anchor="w", pady=(px(2), px(8)))
        self.cat_text = lbl(ri, "", FN.base, TEXT, wraplength=px(520), justify="left")
        self.cat_text.pack(anchor="w")
        row = tk.Frame(ri, bg=CARD)
        row.pack(anchor="w", pady=(px(16), 0))
        RBtn(row, "Сценарий по этой теме", lambda: self.cat_use(True), variant="primary", height=40, pad=18, font=FN.bold).pack(side="left")
        RBtn(row, "Только подставить в «Инфо»", lambda: self.cat_use(False), variant="secondary", height=40, pad=14).pack(side="left", padx=px(8))
        RBtn(ri, "Добавить в мою нишу как шаблон", self.cat_to_niche, variant="ghost", height=34, pad=12).pack(anchor="w", pady=(px(8), 0))
        self.cat_msg = lbl(ri, "", FN.small, GOOD)
        self.cat_msg.pack(anchor="w", pady=(px(6), 0))
        self.cat_items = []
        self.cat_fill()

    def cat_fill(self):
        c = self.cat_cb.get()
        self.cat_items = [x for x in D.CATALOG if c == "Все темы" or x[0] == c]
        self.cat_lb.delete(0, "end")
        for x in self.cat_items:
            self.cat_lb.insert("end", ("%s · %s" % (x[0], x[1])) if c == "Все темы" else x[1])

    def cat_sel(self):
        s = self.cat_lb.curselection()
        return self.cat_items[s[0]] if s and s[0] < len(self.cat_items) else None

    def cat_show(self):
        x = self.cat_sel()
        if x:
            self.cat_title.configure(text=x[1])
            self.cat_meta.configure(text="%s · стиль: %s · сцен: %d" % (x[0], INFO_STYLES[x[3]]["name"], x[4]))
            self.cat_text.configure(text=x[2])

    def cat_use(self, write):
        x = self.cat_sel()
        if not x:
            messagebox.showinfo("Каталог", "Выберите тему в списке.")
            return
        n = self.pn_active()
        self.pn_sync_heroes()
        key = x[3]
        self.info_style.set(key)
        self.info_style_cb.set(INFO_STYLES[key]["name"])
        self.info_on_style()
        self.set_text(self.info_topic, x[2])
        self.info_n.set(x[4])
        self.extra_hint = p_extra_hint(n)
        if write:
            if not self.akey.get().strip():
                self.show_settings()
                return
            self.show_page("info")
            self.info_write()
        else:
            self.cat_msg.configure(text="Тема подставлена в «Инфо». Откройте вкладку «Инфо» и нажмите «Написать сценарий».", fg=GOOD)

    def cat_to_niche(self):
        x = self.cat_sel()
        n = self.pn_active()
        if not x:
            messagebox.showinfo("Каталог", "Выберите тему в списке.")
            return
        if not n:
            messagebox.showinfo("Каталог", "Сначала создайте нишу: напишите её в чате ИИ-мозга.")
            return
        n["templates"].insert(0, {"id": uuid.uuid4().hex[:8], "title": x[1], "topic": x[2], "pack": n.get("pack_active", ""), "n": x[4]})
        self.pn_store()
        self.cat_msg.configure(text="Шаблон «%s» добавлен в нишу «%s»." % (x[1], n["name"]), fg=GOOD)

    # ================================================================ Наборы героев и рисовок
    def p_build_sets(self, f):
        f.columnconfigure(0, weight=1)
        f.rowconfigure(2, weight=1)
        lbl(f, "Наборы героев и рисовок", FN.h2).grid(row=0, column=0, sticky="w")
        lbl(f, "Готовая команда героев и настройки внешнего вида под популярную тему. Один клик, и всё стоит в «Инфо».",
            FN.small, MUTED).grid(row=1, column=0, sticky="w", pady=(px(2), px(8)))
        sf = ScrollFrame(f)
        sf.grid(row=2, column=0, sticky="nsew")
        g = tk.Frame(sf.inner, bg=BG)
        g.pack(fill="both", expand=True)
        for i, s in enumerate(D.SETS):
            c = card(g)
            c.grid(row=i // 2, column=i % 2, sticky="nsew", padx=(0, px(10)), pady=(0, px(10)))
            ci = tk.Frame(c, bg=CARD)
            ci.pack(fill="both", padx=px(16), pady=px(12))
            lbl(ci, s["name"], FN.h2, ACCENT).pack(anchor="w")
            lbl(ci, s["desc"], FN.small, MUTED, wraplength=px(380), justify="left").pack(anchor="w", pady=(px(2), px(6)))
            lbl(ci, "Герои: " + ", ".join(h["name"] for h in s["heroes"]), FN.small, TEXT, wraplength=px(380), justify="left").pack(anchor="w")
            lbl(ci, "Стиль: %s · голос: %s · формат %s" % (INFO_STYLES[s["style"]]["name"], s["mood"], s["size"]), FN.small, DIM,
                wraplength=px(380), justify="left").pack(anchor="w", pady=(px(2), px(8)))
            RBtn(ci, "Применить набор", lambda k=s["key"]: self.set_apply(k), variant="primary", height=34, pad=14).pack(anchor="w")
        self.set_msg = lbl(f, "", FN.small, GOOD, wraplength=px(860), justify="left")
        self.set_msg.grid(row=3, column=0, sticky="w", pady=(px(4), 0))

    def set_apply(self, key):
        s = next(x for x in D.SETS if x["key"] == key)
        cur = load_heroes()
        mode = "replace"
        if cur:
            ans = messagebox.askyesnocancel(
                "Набор «%s»" % s["name"],
                "У вас уже есть герои (%d).\n\nДа: заменить их героями набора (старых сохраню в резервной копии).\nНет: добавить героев набора к вашим.\nОтмена: ничего не менять." % len(cur))
            if ans is None:
                return
            mode = "replace" if ans else "add"
        new = [p_hero(h) for h in s["heroes"]]
        if mode == "add":
            names = {h["name"] for h in new}
            keep = [h for h in cur if h.get("name") not in names]
            if any(h.get("main") for h in new):
                for h in keep:
                    h["main"] = False
            new = keep + new
        n = self.pn_active() or self.pn_new(name=s["name"], about="Ниша создана из набора «%s»" % s["name"])
        if not self.pn_data()["active"]:
            self.pn_data()["active"] = n["id"]
        else:
            self.pn_sync_heroes()
        n["heroes"] = new
        pack = {"id": uuid.uuid4().hex[:8], "name": "Набор: " + s["name"], "style": s["style"], "art_style": s["art_style"],
                "art_hero": s["art_hero"], "capmode": s["capmode"], "trans": s["trans"], "size": s["size"], "mood": s["mood"],
                "tempo": s["tempo"], "cams": [], "overlays": "", "pace": "", "hint": s.get("hint", "")}
        n["packs"] = [p for p in n["packs"] if p.get("name") != pack["name"]] + [pack]
        n["pack_active"] = pack["id"]
        self.pn_activate(n, pack)
        self.p_refresh_ctx()
        self.set_msg.configure(text="Набор «%s» применён: %d героев, рисовка и озвучка выставлены в «Инфо». Он также сохранён как пакет в нише «%s»." % (
            s["name"], len(new), n["name"]), fg=GOOD)

    # ================================================================ Серии
    def p_build_series(self, f):
        f.columnconfigure(1, weight=1)
        f.rowconfigure(2, weight=1)
        lbl(f, "Серии одним нажатием", FN.h2).grid(row=0, column=0, columnspan=2, sticky="w")
        lbl(f, "Одна история делится на части с одними героями и одной рисовкой. ИИ составляет план, пишет все части и собирает ролики по очереди.",
            FN.small, MUTED, wraplength=px(860), justify="left").grid(row=1, column=0, columnspan=2, sticky="w", pady=(px(2), px(8)))
        left = card(f)
        left.grid(row=2, column=0, sticky="n", padx=(0, px(12)))
        li = tk.Frame(left, bg=CARD)
        li.pack(padx=px(16), pady=px(14))
        lbl(li, "О чём серия", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.pm_topic = make_text(li, 6)
        self.pm_topic.configure(width=38)
        self.pm_topic.pack(fill="x")
        r = tk.Frame(li, bg=CARD)
        r.pack(fill="x", pady=(px(10), 0))
        lbl(r, "Частей", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        self.pm_parts = tk.IntVar(value=5)
        Stepper(r, self.pm_parts, 2, 10).pack(side="left")
        r2 = tk.Frame(li, bg=CARD)
        r2.pack(fill="x", pady=(px(8), 0))
        lbl(r2, "Сцен в части", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
        self.pm_scenes = tk.IntVar(value=12)
        Stepper(r2, self.pm_scenes, 6, 30).pack(side="left")
        self.pm_plan_btn = RBtn(li, "1. Составить план серии", self.ser_plan, variant="secondary", height=38, pad=14)
        self.pm_plan_btn.pack(fill="x", pady=(px(12), 0))
        self.pm_build_btn = RBtn(li, "2. Собрать всю серию", self.ser_build, variant="primary", height=42, pad=14, font=FN.bold)
        self.pm_build_btn.pack(fill="x", pady=(px(6), 0))
        self.pm_cost = lbl(li, "", FN.small, DIM, wraplength=px(300), justify="left")
        self.pm_cost.pack(anchor="w", pady=(px(8), 0))
        right = card(f)
        right.grid(row=2, column=1, sticky="nsew")
        ri = tk.Frame(right, bg=CARD)
        ri.pack(fill="both", expand=True, padx=px(16), pady=px(14))
        self.pm_series_title = lbl(ri, "План серии появится здесь", FN.h2)
        self.pm_series_title.pack(anchor="w")
        self.pm_parts_lb = self.p_lb(ri, 60, 9)
        self.pm_parts_lb.pack(fill="x", pady=(px(8), px(6)))
        self.pm_parts_lb.bind("<<ListboxSelect>>", lambda e: self.ser_show())
        lbl(ri, "Краткое содержание выбранной части (можно править):", FN.small, MUTED).pack(anchor="w")
        self.pm_part_txt = make_text(ri, 5)
        self.pm_part_txt.pack(fill="x", pady=(px(4), 0))
        self.pm_series_msg = lbl(ri, "", FN.small, GOOD, wraplength=px(560), justify="left")
        self.pm_series_msg.pack(anchor="w", pady=(px(8), 0))
        self.pm_part_cur = None

    def ser_commit(self):
        if self.pm_plan and self.pm_part_cur is not None and self.pm_part_cur < len(self.pm_plan["parts"]):
            self.pm_plan["parts"][self.pm_part_cur]["brief"] = self.pm_part_txt.get("1.0", "end").strip()

    def ser_show(self):
        self.ser_commit()
        s = self.pm_parts_lb.curselection()
        if self.pm_plan and s:
            self.pm_part_cur = s[0]
            self.set_text(self.pm_part_txt, self.pm_plan["parts"][s[0]]["brief"])

    def ser_plan(self):
        akey = self.akey.get().strip()
        if not akey:
            messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API».")
            self.show_settings()
            return
        topic = self.pm_topic.get("1.0", "end").strip()
        if not topic:
            messagebox.showinfo("Серия", "Опишите, о чём серия.")
            return
        k = int(self.pm_parts.get())
        lang_name = LANGS.get(self.info_lang.get(), next(iter(LANGS.values())))[0]
        n = self.pn_active()
        ctx = p_niche_ctx(n)
        cd = cast_doc(load_heroes())
        sysmsg = ("You plan a serialized short-video story. Return ONLY JSON: "
                  '{"title": str, "parts": [{"title": str, "brief": str}]} with exactly %d parts. All text in %s. Each brief is 3-5 '
                  "sentences: what happens, which recurring hero acts, and how the part ends (every part except the last ends on a "
                  "cliffhanger that makes the viewer open the next part; the last part resolves everything and teases a new series). "
                  "Escalate stakes from part to part and avoid repeating scenes." % (k, lang_name))
        user = "Series idea: %s\n%s\nHeroes:\n%s" % (topic, ctx, cd)
        self.pm_series_msg.configure(text="Составляю план серии…", fg=MUTED)

        def work():
            d = parse_json_text(claude_text(akey, sysmsg, user, 4000, "план серии"))
            parts = [{"title": str(p.get("title") or "Часть")[:80], "brief": str(p.get("brief") or "").strip()}
                     for p in (d.get("parts") or []) if isinstance(p, dict)]
            if not parts:
                raise ValueError("ИИ не вернул план, попробуйте ещё раз")
            return {"title": str(d.get("title") or topic[:50])[:80], "parts": parts[:12], "topic": topic}

        def done(plan, err):
            if err:
                self.pm_series_msg.configure(text="Не получилось: %s" % err, fg=BAD)
                return
            self.pm_plan = plan
            self.pm_series_title.configure(text=plan["title"])
            self.pm_parts_lb.delete(0, "end")
            for i, p in enumerate(plan["parts"], 1):
                self.pm_parts_lb.insert("end", "Часть %d. %s" % (i, p["title"]))
            self.pm_parts_lb.selection_set(0)
            self.pm_part_cur = 0
            self.set_text(self.pm_part_txt, plan["parts"][0]["brief"])
            self.refresh_costs()
            self.ser_cost()
            self.pm_series_msg.configure(text="План готов. Поправьте описания частей при желании и нажмите «Собрать всю серию».", fg=GOOD)
        self.p_bg(work, done, self.pm_plan_btn)

    def ser_cost(self):
        if not self.pm_plan:
            return
        k, n = len(self.pm_plan["parts"]), int(self.pm_scenes.get())
        txt = "Сценарии: примерно $%.2f." % (0.12 * k)
        if self.info_style.get() == "art":
            per = IMAGE_PRICES.get((IMAGE_MODEL, IMAGE_QUALITY), 0.02)
            txt += " Картинки: примерно $%.2f (%d кадров)." % (per * n * k * 0.85, int(n * k * 0.85))
        self.pm_cost.configure(text=txt + " Сборка каждой части занимает несколько минут.")

    def ser_build(self):
        self.ser_commit()
        if not self.pm_plan:
            messagebox.showinfo("Серия", "Сначала составьте план серии.")
            return
        akey, okey = self.akey.get().strip(), self.okey.get().strip()
        if not akey:
            self.show_settings()
            return
        style = self.info_style.get()
        voice = self.info_voice_value()
        if (style == "art" or voice.startswith("openai:")) and not okey:
            messagebox.showinfo("Серия", "Для ИИ-картинок или голосов OpenAI вставьте ключ OpenAI в окне «Ключи API».")
            self.show_settings()
            return
        plan = json.loads(json.dumps(self.pm_plan, ensure_ascii=False))
        k, n = len(plan["parts"]), int(self.pm_scenes.get())
        self.ser_cost()
        if not messagebox.askyesno("Собрать серию", "Будет написано и собрано %d частей. %s\nПродолжить?" % (k, self.pm_cost.cget("text"))):
            return
        lang = self.info_lang.get()
        lang_name = LANGS.get(lang, next(iter(LANGS.values())))[0]
        brand = self.info_brand.get().strip()
        cast = load_heroes()
        extra = getattr(self, "extra_hint", "") or p_extra_hint(self.pn_active())
        cfg = {"lang": lang, "size": self.info_size.get(), "theme": self.info_theme.get(), "style": style, "trans": self.info_trans.get(),
               "capmode": self.info_capmode.get(), "polish": bool(self.info_polish.get()), "clock": "", "clock_note": "",
               "voice": self.info_voice_cb.get(), "mood": self.info_mood.get(), "tempo": int(self.info_tempo.get()), "brand": brand,
               "music": self.info_music.get(), "sounds": bool(self.info_sounds.get()), "objsounds": bool(self.info_objsnd.get()),
               "mood_key": MOODS.get(self.info_mood.get(), ""),
               "art": {"style": self.art_style_txt.get("1.0", "end").strip(), "hero": self.art_hero_txt.get("1.0", "end").strip()}}
        tune, music = self.info_tune(), self.info_music.get() or None
        root = OUT_ROOT / time.strftime("series_%Y%m%d_%H%M%S")
        root.mkdir(parents=True, exist_ok=True)
        self.pm_series_msg.configure(text="Собираю серию, это надолго. Можно свернуть окно: ход работы виден в журнале.", fg=MUTED)

        def work():
            done_parts = []
            for i, part in enumerate(plan["parts"], 1):
                self.log("Серия: часть %d из %d, пишу сценарий…" % (i, k))
                topic = ("SERIES: %s\nSeries idea: %s\nThis is part %d of %d: %s\n%s\nKeep the same heroes and the same look as in the "
                         "other parts. Do not repeat events from the previous parts." % (plan["title"], plan["topic"], i, k, part["title"], part["brief"]))
                r = gen_info_script(akey, topic, n, lang_name, i, k, brand, extra, style, cast)
                r.update(cfg)
                r["topic"] = topic
                r["cast"] = cast
                folder = root / ("part_%02d" % i)
                (folder / "audio").mkdir(parents=True, exist_ok=True)
                (folder / "info.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
                self.log("Серия: часть %d из %d, собираю видео…" % (i, k))
                out = render_info_video(folder, r, voice, okey, self.log, tune, music)
                try:
                    summ = " ".join(s.get("narration", "") for s in r["scenes"])
                    pk = p_package(akey, "%s. Часть %d: %s" % (plan["title"], i, part["title"]), summ, lang_name)
                    (folder / "upload_pack.txt").write_text(p_package_text(pk), encoding="utf-8")
                except Exception as ex:
                    self.log("Не удалось подготовить заголовки для части %d: %s" % (i, ex))
                done_parts.append(str(out))
                self.log("ГОТОВО: часть %d из %d" % (i, k))
            return done_parts

        def done(res, err):
            if err:
                self.pm_series_msg.configure(text="Остановилось на ошибке: %s\nГотовые части лежат в папке серии." % err, fg=BAD)
                open_path(root)
                return
            self.refresh_costs()
            self.pm_series_msg.configure(text="Серия готова: %d роликов. Рядом с каждым лежит файл upload_pack.txt с заголовками, описанием и хэштегами." % len(res), fg=GOOD)
            self.p_say("ai", "Серия «%s» готова: %d частей. Выкладывай по одной в день, в конце каждой напомни, что завтра продолжение." % (plan["title"], len(res)))
            open_path(root)
        self.p_bg(work, done, self.pm_build_btn)

    # ================================================================ Упаковка и обложки
    def p_build_pack(self, f):
        f.columnconfigure(1, weight=1)
        f.rowconfigure(2, weight=1)
        lbl(f, "Упаковка: заголовки, описание, хэштеги, обложки", FN.h2).grid(row=0, column=0, columnspan=2, sticky="w")
        lbl(f, "Для текущего ролика из «Инфо» (или по вашему описанию). Получите 5 заголовков, описание, хэштеги под YouTube Shorts, TikTok и Reels, "
               "закреплённый комментарий и три готовые обложки.", FN.small, MUTED, wraplength=px(860), justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(px(2), px(8)))
        left = card(f)
        left.grid(row=2, column=0, sticky="n", padx=(0, px(12)))
        li = tk.Frame(left, bg=CARD)
        li.pack(padx=px(16), pady=px(14))
        lbl(li, "Описание ролика (пусто = взять из «Инфо»)", FN.small, MUTED).pack(anchor="w", pady=(0, px(3)))
        self.pk_text = make_text(li, 7)
        self.pk_text.configure(width=38)
        self.pk_text.pack(fill="x")
        self.pk_btn = RBtn(li, "Сделать пакет и обложки", self.pk_go, variant="primary", height=42, pad=14, font=FN.bold)
        self.pk_btn.pack(fill="x", pady=(px(12), 0))
        RBtn(li, "Открыть папку", self.pk_open, variant="ghost", height=32, pad=12).pack(fill="x", pady=(px(4), 0))
        self.pk_msg = lbl(li, "", FN.small, MUTED, wraplength=px(300), justify="left")
        self.pk_msg.pack(anchor="w", pady=(px(8), 0))
        right = tk.Frame(f, bg=BG)
        right.grid(row=2, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        self.pk_covers = tk.Frame(right, bg=BG)
        self.pk_covers.grid(row=0, column=0, sticky="w", pady=(0, px(8)))
        self.pk_out = make_text(right, 14)
        self.pk_out.grid(row=1, column=0, sticky="nsew")
        self.pk_dir = None
        self._pk_imgs = []

    def pk_open(self):
        if self.pk_dir:
            open_path(self.pk_dir)
        else:
            messagebox.showinfo("Упаковка", "Сначала сделайте пакет.")

    def pk_base_image(self, W, H):
        try:
            if self.info and self.info.get("scenes"):
                scs = self.info["scenes"]
                pick = next((s for s in scs if (s.get("visual") or {}).get("type") == "art" and art_file(s)), None)
                s = pick or scs[min(1, len(scs) - 1)]
                register_cast(load_heroes())
                set_art_dir(self.info_folder)
                dur = self.info_dur(s)
                s = dict(s)
                s["narration"] = ""            # на обложке субтитры не нужны
                sc = InfoScene(s, dur, W, H, self.info_theme.get(), None, (self.info or {}).get("icons"), self.info_style.get(), "cut",
                               None, "sub", None, 0.0)
                return sc.frame(dur * 0.55).convert("RGB")
        except Exception as e:
            self.write_log("Кадр для обложки не получился (%s), беру фон." % e)
        return p_gradient(W, H)

    def pk_go(self):
        akey = self.akey.get().strip()
        if not akey:
            messagebox.showerror("Ошибка", "Вставьте ключ Anthropic в окне «Ключи API».")
            self.show_settings()
            return
        text = self.pk_text.get("1.0", "end").strip()
        title = (self.info or {}).get("title", "") if self.info else ""
        if not text and self.info and self.info.get("scenes"):
            text = " ".join(s.get("narration", "") for s in self.info["scenes"])
        if not text:
            messagebox.showinfo("Упаковка", "Опишите ролик или сначала напишите сценарий в «Инфо».")
            return
        lang_name = LANGS.get(self.info_lang.get(), next(iter(LANGS.values())))[0]
        ctx = p_niche_ctx(self.pn_active())
        size = INFO_SIZES.get(self.info_size.get(), (1080, 1920))
        W, H = (1280, 720) if size[0] > size[1] else (1080, 1920)
        base = self.pk_base_image(W, H)
        brand = self.info_brand.get().strip()
        out = (self.info_folder / "package") if (self.info_folder and not self.pk_text.get("1.0", "end").strip()) else \
            (p_dir() / "packages" / time.strftime("%Y%m%d_%H%M%S"))
        self.pk_msg.configure(text="ИИ готовит пакет…", fg=MUTED)

        def work():
            pk = p_package(akey, title or text[:60], text, lang_name, ctx)
            out.mkdir(parents=True, exist_ok=True)
            texts = pk["cover_texts"] or [title.upper() or "СМОТРИ"]
            files = []
            for i in range(3):
                im = p_cover(base, texts[i % len(texts)], i, brand)
                p = out / ("cover_%d.jpg" % (i + 1))
                im.save(str(p), quality=92)
                files.append(p)
            (out / "upload_pack.txt").write_text(p_package_text(pk), encoding="utf-8")
            return pk, files

        def done(res, err):
            if err:
                self.pk_msg.configure(text="Не получилось: %s" % err, fg=BAD)
                return
            pk, files = res
            self.pk_dir = out
            self.refresh_costs()
            self.pk_out.delete("1.0", "end")
            self.pk_out.insert("1.0", p_package_text(pk))
            for w in self.pk_covers.winfo_children():
                w.destroy()
            self._pk_imgs = []
            from PIL import Image
            for p in files:
                try:
                    im = Image.open(str(p))
                    im.thumbnail((px(210), px(210)) if W < H else (px(280), px(160)))
                    ph = ImageTk.PhotoImage(im)
                    self._pk_imgs.append(ph)
                    tk.Label(self.pk_covers, image=ph, bg=BG, bd=0).pack(side="left", padx=(0, px(8)))
                except Exception:
                    pass
            self.pk_msg.configure(text="Готово. Обложки и файл upload_pack.txt сохранены в папку.", fg=GOOD)
        self.p_bg(work, done, self.pk_btn)

    # ================================================================ Монетизация
    def p_build_money(self, f):
        f.columnconfigure(0, weight=1)
        lbl(f, "Путь к монетизации", FN.h2).grid(row=0, column=0, sticky="w")
        lbl(f, "Введите свои цифры раз в несколько дней: программа покажет прогресс и подскажет следующий шаг. "
               "Условия площадок меняются, проверяйте актуальные в кабинете YouTube Studio или TikTok.", FN.small, MUTED,
            wraplength=px(860), justify="left").grid(row=1, column=0, sticky="w", pady=(px(2), px(8)))
        c = card(f)
        c.grid(row=2, column=0, sticky="ew")
        ci = tk.Frame(c, bg=CARD)
        ci.pack(fill="x", padx=px(18), pady=px(14))
        r = tk.Frame(ci, bg=CARD)
        r.pack(fill="x")
        lbl(r, "Площадка", FN.small, MUTED).pack(side="left")
        self.mn_plat = ttk.Combobox(r, values=["YouTube", "TikTok"], state="readonly", width=12, style="Dark.TCombobox", font=FN.base)
        self.mn_plat.set("YouTube")
        self.mn_plat.pack(side="left", padx=(px(8), px(18)))
        self.mn_plat.bind("<<ComboboxSelected>>", lambda e: self.pm_refresh())
        self.mn_ent = {}
        self.mn_lbl = {}
        self.mn_row = tk.Frame(ci, bg=CARD)
        self.mn_row.pack(fill="x", pady=(px(10), 0))
        for key in ("subs", "hours", "views", "week"):
            col = tk.Frame(self.mn_row, bg=CARD)
            col.pack(side="left", padx=(0, px(12)))
            self.mn_lbl[key] = lbl(col, "", FN.small, MUTED)
            self.mn_lbl[key].pack(anchor="w", pady=(0, px(2)))
            e = make_entry(col)
            e.configure(width=12)
            e.pack(ipady=px(4))
            self.mn_ent[key] = e
        RBtn(ci, "Сохранить цифры", self.mn_save, variant="primary", height=34, pad=14).pack(anchor="w", pady=(px(10), 0))
        self.mn_bars = tk.Frame(ci, bg=CARD)
        self.mn_bars.pack(fill="x", pady=(px(12), 0))
        self.mn_eta = lbl(ci, "", FN.base, GOLD_TXT, wraplength=px(800), justify="left")
        self.mn_eta.pack(anchor="w", pady=(px(6), 0))
        c2 = card(f)
        c2.grid(row=3, column=0, sticky="ew", pady=(px(10), 0))
        c2i = tk.Frame(c2, bg=CARD)
        c2i.pack(fill="x", padx=px(18), pady=px(12))
        top = tk.Frame(c2i, bg=CARD)
        top.pack(fill="x")
        lbl(top, "План на сегодня", FN.bold).pack(side="left")
        self.mn_streak = lbl(top, "", FN.small, MUTED)
        self.mn_streak.pack(side="right")
        self.mn_vars = []
        for i, t in enumerate(D.DAILY_TASKS):
            v = tk.BooleanVar(value=False)
            rr = tk.Frame(c2i, bg=CARD)
            rr.pack(anchor="w", pady=(px(5), 0))
            Toggle(rr, v).pack(side="left")
            lbl(rr, "  " + t, FN.base).pack(side="left")
            v.trace_add("write", lambda *a: self.mn_tasks_save())
            self.mn_vars.append(v)
        c3 = card(f)
        c3.grid(row=4, column=0, sticky="ew", pady=(px(10), 0))
        c3i = tk.Frame(c3, bg=CARD)
        c3i.pack(fill="x", padx=px(18), pady=px(12))
        self.mn_mot = lbl(c3i, "", FN.base, TEXT, wraplength=px(780), justify="left")
        self.mn_mot.pack(anchor="w")
        row = tk.Frame(c3i, bg=CARD)
        row.pack(anchor="w", pady=(px(8), 0))
        RBtn(row, "Спросить ИИ-мозг: мой план до монетизации", lambda: (self.p_show("brain"), self.p_quick("money")), variant="secondary",
             height=34, pad=14).pack(side="left")
        self._mn_loading = False

    def mn_cfg(self):
        plat = self.mn_plat.get()
        if plat == "TikTok":
            return {"labels": {"subs": "Подписчики", "hours": "-", "views": "Просмотры за 30 дней", "week": "Прирост подписчиков в неделю"},
                    "bars": [("Подписчики", "subs", 10000), ("Просмотры за 30 дней", "views", 100000)]}
        return {"labels": {"subs": "Подписчики", "hours": "Часы просмотра (за 12 мес.)", "views": "Просмотры Shorts за 90 дней", "week": "Прирост подписчиков в неделю"},
                "bars": [("Подписчики (1000)", "subs", 1000), ("Часы просмотра (4000)", "hours", 4000), ("Или просмотры Shorts (10 млн)", "views", 10000000)]}

    def pm_refresh(self):
        self._mn_loading = True
        st = p_load("state.json", {})
        mon = st.get("mon") or {}
        plat = self.mn_plat.get()
        d = mon.get(plat, {})
        cfg = self.mn_cfg()
        for k, e in self.mn_ent.items():
            self.mn_lbl[k].configure(text=cfg["labels"][k] if cfg["labels"][k] != "-" else "")
            e.configure(state="normal")
            e.delete(0, "end")
            e.insert(0, str(d.get(k, 0)))
            if cfg["labels"][k] == "-":
                e.configure(state="disabled")
        for w in self.mn_bars.winfo_children():
            w.destroy()
        for title, key, goal in cfg["bars"]:
            val = int(d.get(key, 0) or 0)
            pct = max(0.0, min(1.0, val / float(goal)))
            rr = tk.Frame(self.mn_bars, bg=CARD)
            rr.pack(fill="x", pady=(px(3), 0))
            lbl(rr, title, FN.small, MUTED, width=30, anchor="w").pack(side="left")
            cv = tk.Canvas(rr, width=px(360), height=px(14), bg=CARD, highlightthickness=0)
            cv.pack(side="left")
            rrect(cv, 0, 0, px(360), px(14), px(7), fill=FIELD, outline="")
            if pct > 0.01:
                rrect(cv, 0, 0, max(px(14), int(px(360) * pct)), px(14), px(7), fill=ACCENT, outline="")
            lbl(rr, "  %d из %s  (%d%%)" % (val, "{:,}".format(goal).replace(",", " "), int(pct * 100)), FN.small, TEXT).pack(side="left")
        gain = int(d.get("week", 0) or 0)
        subs = int(d.get("subs", 0) or 0)
        goal_subs = cfg["bars"][0][2]
        if subs >= goal_subs:
            eta = "Порог по подписчикам пройден! Проверьте остальные условия."
        elif gain > 0:
            weeks = (goal_subs - subs) / float(gain)
            eta = "При приросте %d в неделю порог по подписчикам будет примерно через %d нед. Это оценка: темп меняется." % (gain, int(weeks + 0.99))
        else:
            eta = "Укажите прирост подписчиков в неделю, и я посчитаю, сколько осталось до порога."
        self.mn_eta.configure(text=eta)
        today = time.strftime("%Y-%m-%d")
        done = (st.get("tasks") or {}).get(today, [])
        for i, v in enumerate(self.mn_vars):
            v.set(i in done)
        self.mn_streak.configure(text="Дней подряд с делом: %d" % self.mn_streak_calc(st))
        g, mot = p_greeting()
        self.mn_mot.configure(text="Мысль дня: " + mot)
        self._mn_loading = False

    def mn_save(self):
        st = p_load("state.json", {})
        mon = st.setdefault("mon", {})
        d = {}
        for k, e in self.mn_ent.items():
            try:
                d[k] = int(re.sub(r"[^\d]", "", e.get()) or 0)
            except ValueError:
                d[k] = 0
        mon[self.mn_plat.get()] = d
        p_save("state.json", st)
        self.pm_refresh()

    def mn_tasks_save(self):
        if getattr(self, "_mn_loading", False):
            return
        st = p_load("state.json", {})
        tasks = st.setdefault("tasks", {})
        tasks[time.strftime("%Y-%m-%d")] = [i for i, v in enumerate(self.mn_vars) if v.get()]
        p_save("state.json", st)
        self.mn_streak.configure(text="Дней подряд с делом: %d" % self.mn_streak_calc(st))

    def mn_streak_calc(self, st):
        tasks = st.get("tasks") or {}
        day, n = datetime.date.today(), 0
        if not tasks.get(day.strftime("%Y-%m-%d")):
            day -= datetime.timedelta(days=1)
        while tasks.get(day.strftime("%Y-%m-%d")):
            n += 1
            day -= datetime.timedelta(days=1)
        return n

    # ================================================================ Обучение и поддержка
    def p_build_learn(self, f):
        f.columnconfigure(1, weight=1)
        f.rowconfigure(2, weight=1)
        lbl(f, "Обучение и поддержка", FN.h2).grid(row=0, column=0, columnspan=2, sticky="w")
        lbl(f, "Короткие уроки по росту канала и монетизации. Читаются за 2 минуты.", FN.small, MUTED).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(px(2), px(8)))
        left = card(f)
        left.grid(row=2, column=0, sticky="ns", padx=(0, px(12)))
        li = tk.Frame(left, bg=CARD)
        li.pack(padx=px(12), pady=px(12))
        self.ln_lb = self.p_lb(li, 36, 14)
        self.ln_lb.pack()
        for t, _ in D.LESSONS:
            self.ln_lb.insert("end", t)
        self.ln_lb.bind("<<ListboxSelect>>", lambda e: self.ln_show())
        RBtn(li, "Написать в поддержку (%s)" % D.SUPPORT_CONTACT, lambda: webbrowser.open(D.SUPPORT_URL), variant="secondary", height=36,
             pad=12).pack(fill="x", pady=(px(10), 0))
        lbl(li, "Приоритетные ответы для владельцев премиума.", FN.small, DIM, wraplength=px(270), justify="left").pack(anchor="w", pady=(px(4), 0))
        right = card(f)
        right.grid(row=2, column=1, sticky="nsew")
        ri = tk.Frame(right, bg=CARD)
        ri.pack(fill="both", expand=True, padx=px(18), pady=px(14))
        self.ln_title = lbl(ri, "Выберите урок слева", FN.h2)
        self.ln_title.pack(anchor="w")
        self.ln_body = lbl(ri, "", FN.base, TEXT, wraplength=px(560), justify="left")
        self.ln_body.pack(anchor="w", pady=(px(8), 0))
        self.ln_lb.selection_set(0)
        self.ln_show()

    def ln_show(self):
        s = self.ln_lb.curselection()
        if s:
            t, b = D.LESSONS[s[0]]
            self.ln_title.configure(text=t)
            self.ln_body.configure(text=b)

    # ================================================================ ИИ-офис (анимация ожидания)
    OF_PHRASES = {"writer": ("Пишу сценарий…", "Придумываю концовку…", "Подбираю цепкую первую фразу…", "Проверяю логику сюжета…"),
                  "artist": ("Рисую кадр…", "Подбираю цвета…", "Рисую героя одинаково…", "Добавляю свет и тени…"),
                  "voice": ("Озвучиваю…", "Записываю дубль…", "Делаю голос выразительнее…", "Проверяю дыхание…"),
                  "editor": ("Склеиваю сцены…", "Двигаю камеру…", "Добавляю звуки…", "Собираю ролик…")}
    OF_NAMES = (("writer", "Сценарист"), ("artist", "Художник"), ("voice", "Диктор"), ("editor", "Монтажёр"))

    def office_build(self):
        self.of_role, self.of_phrase, self.of_f = "writer", self.OF_PHRASES["writer"][0], 0
        self.of_done_until, self.of_was_busy, self.of_note_t = 0.0, False, 0.0
        self.of_cv = tk.Canvas(self, height=px(124), bg="#141417", highlightthickness=0, bd=0)
        self.of_cv.bind("<Button-1>", lambda e: self.of_on.set(False))
        self.of_shown = False
        self.after(400, self.office_tick)

    def office_note(self, msg):
        m = str(msg).lower()
        role = None
        if "озвуч" in m or "голос" in m:
            role = "voice"
        elif "картин" in m or "рису" in m or "нарисов" in m:
            role = "artist"
        elif "сценар" in m or "план серии" in m or "claude" in m or "пишу" in m:
            role = "writer"
        elif "сцена" in m or "собира" in m or "ffmpeg" in m or "кадр" in m or "серия" in m or "часть" in m:
            role = "editor"
        if role and hasattr(self, "of_role"):
            if role != self.of_role:
                self.of_role = role
                self.of_phrase = self.OF_PHRASES[role][0]
            self.of_note_t = time.time()
        if msg.startswith("ГОТОВО") and hasattr(self, "of_role") and self.busy <= 1:
            self.of_done_until = time.time() + 3.0

    def office_tick(self):
        try:
            now = time.time()
            want = bool(self.of_on.get()) and (self.busy > 0 or now < self.of_done_until)
            if self.busy > 0:
                self.of_was_busy = True
            elif self.of_was_busy:
                self.of_was_busy = False
                self.of_done_until = now + 2.5
                want = bool(self.of_on.get())
            if want and not self.of_shown:
                self.of_cv.grid(row=3, column=1, sticky="ew", padx=px(24), pady=(0, px(10)))
                self.of_shown = True
            elif not want and self.of_shown:
                self.of_cv.grid_remove()
                self.of_shown = False
            if self.of_shown:
                self.of_f += 1
                if self.of_f % 40 == 0 and self.busy > 0:
                    self.of_phrase = random.choice(self.OF_PHRASES[self.of_role])
                self.office_draw(self.busy <= 0)
                self.after(90, self.office_tick)
            else:
                self.after(400, self.office_tick)
        except tk.TclError:
            return

    def office_draw(self, done):
        import math
        cv, f = self.of_cv, self.of_f
        cv.delete("all")
        W = max(cv.winfo_width(), px(600))
        H = px(124)
        cv.create_rectangle(0, 0, W, H, fill="#18181C", outline="")
        cv.create_rectangle(0, int(H * 0.72), W, H, fill="#232328", outline="")
        cv.create_text(px(10), px(8), text="ИИ-ОФИС NBS", fill=ACCENT, anchor="nw", font=FN.tiny)
        # окно и часы
        cv.create_rectangle(px(12), px(26), px(52), px(58), fill="#0E0E10", outline="#3A3A41")
        for sx, sy in ((20, 34), (36, 42), (44, 32), (26, 50)):
            if (f // 5 + sx) % 4:
                cv.create_oval(px(sx), px(sy), px(sx) + 2, px(sy) + 2, fill="#f3e6a0", outline="")
        cx0, cy0 = W - px(30), px(36)
        cv.create_oval(cx0 - px(14), cy0 - px(14), cx0 + px(14), cy0 + px(14), fill="#0E0E10", outline="#3A3A41")
        a = f * 0.12
        cv.create_line(cx0, cy0, cx0 + px(10) * math.sin(a), cy0 - px(10) * math.cos(a), fill=ACCENT, width=2)
        cv.create_line(cx0, cy0, cx0 + px(6) * math.sin(a / 12), cy0 - px(6) * math.cos(a / 12), fill=TEXT, width=2)
        n = len(self.OF_NAMES)
        span = min(W - px(160), px(900))
        x0 = (W - span) / 2 + span / (2 * n)
        by = H - px(6)
        shirts = {"writer": "#3f7fd6", "artist": "#c94b4b", "voice": "#8a62c9", "editor": "#3f8a5a"}
        for i, (role, name) in enumerate(self.OF_NAMES):
            cx = int(x0 + i * span / n)
            act = (not done) and role == self.of_role
            top = by - px(20)
            cv.create_rectangle(cx - px(48), top, cx + px(48), by, fill="#6b4a2f" if act else "#4d3825", outline=ACCENT if act else "#2b2118",
                                width=2 if act else 1)
            hy = top - px(30)
            if done:
                hy -= abs(int(3 * math.sin(f * 0.6 + i)))
            elif not act:
                hy += px(4)
            col = shirts[role]
            if not act and not done:
                col = "#3a4056"
            cv.create_rectangle(cx - px(11), hy + px(10), cx + px(11), top, fill=col, outline="")
            cv.create_oval(cx - px(9), hy - px(9), cx + px(9), hy + px(9), fill="#e8c39e", outline="")
            cv.create_arc(cx - px(9), hy - px(10), cx + px(9), hy + px(6), start=0, extent=180, fill="#3b2a1c", outline="")
            if act or done:
                cv.create_oval(cx - px(5), hy - px(2), cx - px(3), hy, fill="#111", outline="")
                cv.create_oval(cx + px(3), hy - px(2), cx + px(5), hy, fill="#111", outline="")
                if done:
                    cv.create_arc(cx - px(4), hy, cx + px(4), hy + px(6), start=200, extent=140, style="arc", outline="#111", width=2)
                    cv.create_line(cx - px(11), hy + px(14), cx - px(18), hy - px(2) + int(4 * math.sin(f * 0.8)), fill=col, width=px(4))
                    cv.create_line(cx + px(11), hy + px(14), cx + px(18), hy - px(2) + int(4 * math.cos(f * 0.8)), fill=col, width=px(4))
            else:
                cv.create_line(cx - px(5), hy, cx - px(2), hy, fill="#111", width=2)
                cv.create_line(cx + px(2), hy, cx + px(5), hy, fill="#111", width=2)
                cv.create_text(cx + px(16), hy - px(10) - (f // 3 % 6), text="z", fill="#8a92b0", font=FN.tiny)
                cv.create_oval(cx + px(30), top - px(8), cx + px(38), top, fill="#d8d8d8", outline="")      # кружка
            cv.create_text(cx, by - px(9), text=name, fill=TEXT if act else DIM, font=FN.tiny)
            if role == "writer":
                cv.create_rectangle(cx - px(14), top - px(14), cx + px(14), top - px(1), fill="#0E0E10", outline="#6a7390")
                if act:
                    for k in range((f // 2) % 5):
                        cv.create_line(cx - px(11), top - px(11) + k * px(2), cx - px(11) + px(8 + (k * 5) % 14), top - px(11) + k * px(2), fill="#6fd08c")
                    bob = f % 4 // 2
                    cv.create_oval(cx - px(8), top - px(2) - bob, cx - px(4), top + px(1) - bob, fill="#e8c39e", outline="")
                    cv.create_oval(cx + px(4), top - px(2) + bob, cx + px(8), top + px(1) + bob, fill="#e8c39e", outline="")
                cv.create_oval(cx - px(7), hy - px(3), cx - px(1), hy + px(3), outline="#ddd")     # очки
                cv.create_oval(cx + px(1), hy - px(3), cx + px(7), hy + px(3), outline="#ddd")
            elif role == "artist":
                ex = cx - px(46)
                cv.create_line(ex, top, ex - px(6), top - px(50), fill="#8a6a3a", width=2)
                cv.create_line(ex + px(26), top, ex + px(32), top - px(50), fill="#8a6a3a", width=2)
                cv.create_rectangle(ex - px(8), top - px(48), ex + px(34), top - px(14), fill="#f1e6c9", outline="#8a6a3a")
                if act:
                    cols = ("#e5483b", "#f3b52e", "#3f7fd6", "#47b878")
                    for k in range((f // 3) % 8 + 1):
                        cv.create_line(ex - px(4) + (k * 11) % 34, top - px(44) + (k * 7) % 26, ex + px(2) + (k * 11) % 34, top - px(38) + (k * 7) % 26,
                                       fill=cols[k % 4], width=px(3))
                    sw = int(6 * math.sin(f * 0.7))
                    cv.create_line(cx - px(10), hy + px(16), ex + px(18) + sw, top - px(30) + sw, fill=col, width=px(4))
                cv.create_arc(cx - px(10), hy - px(14), cx + px(10), hy - px(2), start=0, extent=180, fill="#c94b4b", outline="")   # берет
            elif role == "voice":
                cv.create_line(cx + px(24), top, cx + px(24), top - px(26), fill="#9aa0aa", width=2)
                cv.create_oval(cx + px(20), top - px(34), cx + px(28), top - px(24), fill="#d8d8d8", outline="#555")
                cv.create_arc(cx - px(11), hy - px(11), cx + px(11), hy + px(6), start=0, extent=180, style="arc", outline="#222", width=3)  # наушники
                cv.create_oval(cx - px(13), hy - px(3), cx - px(8), hy + px(5), fill="#222", outline="")
                cv.create_oval(cx + px(8), hy - px(3), cx + px(13), hy + px(5), fill="#222", outline="")
                if act:
                    for k in range(3):
                        r = px(8) + ((f * 2 + k * 8) % 28)
                        cv.create_arc(cx + px(24) - r, top - px(29) - r, cx + px(24) + r, top - px(29) + r, start=-40, extent=80, style="arc",
                                      outline=("#9ad0ff" if k % 2 else "#e0f0ff"), width=2)
            else:
                cv.create_rectangle(cx - px(20), top - px(30), cx + px(20), top - px(2), fill="#0E0E10", outline="#6a7390")
                for k, c in enumerate(("#3f7fd6", "#e8892f", "#47b878")):
                    cv.create_rectangle(cx - px(17) + k * px(12), top - px(12), cx - px(8) + k * px(13), top - px(7), fill=c, outline="")
                if act:
                    pxh = cx - px(17) + (f * 2) % px(34)
                    cv.create_line(pxh, top - px(28), pxh, top - px(5), fill="#ff5a5a", width=2)
                    sp = f % 8
                    cv.create_arc(cx + px(22), top - px(22), cx + px(34), top - px(10), start=sp * 45, extent=270, style="arc", outline=ACCENT, width=2)
            if act and not done:
                bt = self.of_phrase
                bw = px(7) * len(bt) // 1 + px(16)
                bx = max(px(6), min(W - bw - px(6), cx - bw // 2))
                cv.create_rectangle(bx, px(6), bx + bw, px(28), fill="#f4ecd4", outline="")
                cv.create_polygon(cx - px(5), px(28), cx + px(5), px(28), cx, px(35), fill="#f4ecd4", outline="")
                cv.create_text(bx + bw // 2, px(17), text=bt, fill="#222", font=FN.small)
        if done:
            cv.create_rectangle(W // 2 - px(130), px(6), W // 2 + px(130), px(30), fill="#f4ecd4", outline="")
            cv.create_text(W // 2, px(18), text="Готово! Ролик ждёт вас в папке", fill="#222", font=FN.bold)
            for k in range(16):
                rx = (k * 97 + f * 7) % W
                ry = (k * 53 + f * 5) % (H - px(10))
                cv.create_rectangle(rx, ry, rx + px(4), ry + px(4), fill=("#f3b52e", "#e5483b", "#3f7fd6", "#47b878")[k % 4], outline="")

    # ================================================================ НБС: живой робот-талисман
    def mascot_build(self, parent):
        self.mc_f, self.mc_wave_until, self.mc_blink = 0, 0.0, 0
        self.mc = tk.Canvas(parent, width=px(92), height=px(86), bg=BG, highlightthickness=0, bd=0)
        self.mc.pack(side="left", padx=(0, px(12)))
        self.mc.bind("<Button-1>", lambda e: setattr(self, "mc_wave_until", time.time() + 2.0))
        self.after(300, self.mascot_tick)

    def mascot_tick(self):
        try:
            if self.mc.winfo_viewable():
                self.mc_f += 1
                self.mascot_draw()
                self.after(80, self.mascot_tick)
            else:
                self.after(400, self.mascot_tick)
        except tk.TclError:
            return

    def mascot_draw(self):
        import math
        cv, f, now = self.mc, self.mc_f, time.time()
        cv.delete("all")
        W, H = px(92), px(86)
        talking = bool(self.pm_typing)
        happy = now < self.of_done_until if hasattr(self, "of_done_until") else False
        waving = now < self.mc_wave_until
        thinking = (not talking) and (self.busy > 0 or bool(self.pm_think.cget("text")))
        cx = W // 2
        bob = int(math.sin(f * 0.18) * px(2)) + (int(abs(math.sin(f * 0.5)) * px(3)) if happy else 0)
        top = px(20) + bob
        # антенна с мигающим шариком
        cv.create_line(cx, top, cx, top - px(10), fill="#8a8f9e", width=2)
        glow = 0.5 + 0.5 * math.sin(f * 0.25)
        ball = "#%02x%02x%02x" % (int(200 + 40 * glow), int(160 + 50 * glow), int(40 + 40 * glow))
        cv.create_oval(cx - px(4), top - px(17), cx + px(4), top - px(9), fill=ball, outline="")
        # тело и руки
        body_t = top + px(36)
        cv.create_rectangle(cx - px(15), body_t, cx + px(15), body_t + px(22), fill=ACCENT, outline="#9e7f24", width=2)
        cv.create_text(cx, body_t + px(11), text="NBS", fill=ON_ACCENT, font=FN.tiny)
        la = (-1, 1)
        for side in la:
            sx = cx + side * px(15)
            if (waving or happy) and side == 1:
                ang = math.sin(f * 0.7) * 0.6
                ex, ey = sx + px(10) + int(math.sin(ang) * px(6)), body_t - px(10)
            elif happy:
                ex, ey = sx - px(9), body_t - px(8)
            else:
                ex, ey = sx + side * px(8), body_t + px(16)
            cv.create_line(sx, body_t + px(5), ex, ey, fill="#8a8f9e", width=px(3))
            cv.create_oval(ex - px(3), ey - px(3), ex + px(3), ey + px(3), fill=ACCENT, outline="")
        # ножки
        cv.create_rectangle(cx - px(10), body_t + px(22), cx - px(4), body_t + px(26), fill="#555b6b", outline="")
        cv.create_rectangle(cx + px(4), body_t + px(22), cx + px(10), body_t + px(26), fill="#555b6b", outline="")
        # голова и экран лица
        rrect(cv, cx - px(24), top, cx + px(24), top + px(38), px(12), fill="#1d2233", outline=ACCENT, width=2)
        rrect(cv, cx - px(19), top + px(5), cx + px(19), top + px(33), px(8), fill="#0b0f1c", outline="")
        # глаза следят за курсором
        try:
            mx = (self.winfo_pointerx() - self.mc.winfo_rootx() - cx) / 120.0
            my = (self.winfo_pointery() - self.mc.winfo_rooty() - top) / 120.0
        except tk.TclError:
            mx = my = 0
        mx, my = max(-1, min(1, mx)), max(-1, min(1, my))
        if thinking:
            mx, my = 0.6, -0.8
        self.mc_blink = self.mc_blink - 1 if self.mc_blink > 0 else (3 if f % 47 == 0 else 0)
        ey = top + px(16)
        for side in (-1, 1):
            ex = cx + side * px(9)
            if happy:
                cv.create_arc(ex - px(5), ey - px(3), ex + px(5), ey + px(7), start=20, extent=140, style="arc", outline="#f3d37a", width=3)
            elif self.mc_blink > 0:
                cv.create_line(ex - px(5), ey, ex + px(5), ey, fill="#f3d37a", width=3)
            else:
                cv.create_oval(ex - px(6), ey - px(7), ex + px(6), ey + px(7), fill="#f3d37a", outline="")
                cv.create_oval(ex - px(2) + mx * px(3), ey - px(3) + my * px(3), ex + px(2) + mx * px(3), ey + px(3) + my * px(3), fill="#1d2233", outline="")
        # рот
        my_ = top + px(27)
        if talking:
            h = 1 + int(abs(math.sin(f * 0.9)) * px(4))
            cv.create_oval(cx - px(4), my_ - h // 2, cx + px(4), my_ + h, fill="#f3d37a", outline="")
        elif happy:
            cv.create_arc(cx - px(6), my_ - px(5), cx + px(6), my_ + px(3), start=200, extent=140, style="arc", outline="#f3d37a", width=2)
        elif thinking:
            for k in range(3):
                if (f // 4) % 4 > k:
                    cv.create_oval(cx - px(7) + k * px(7), my_, cx - px(4) + k * px(7), my_ + px(3), fill="#f3d37a", outline="")
        else:
            cv.create_line(cx - px(4), my_, cx + px(4), my_, fill="#f3d37a", width=2)
        if happy:
            cv.create_oval(cx - px(17), my_ - px(4), cx - px(12), my_, fill="#e0707a", outline="")
            cv.create_oval(cx + px(12), my_ - px(4), cx + px(17), my_, fill="#e0707a", outline="")
