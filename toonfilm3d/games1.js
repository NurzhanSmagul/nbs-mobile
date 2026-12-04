// NBS PREMIUM · «100 игр»: блок 1 «Шары», игры 2–10. Каждая игра: G3[имя] = { init(Q, seed, o), frame(Q, t, vert, CO, en) }.
// Физика считается заранее (init) и хранится по кадрам 60 к/с, поэтому по ролику можно перематывать.
(() => {
'use strict';
const cl = (v, a, b) => Math.max(a, Math.min(b, v)), sm = u => { u = cl(u, 0, 1); return u * u * (3 - 2 * u); };
const rnd = s => { let a = (s * 9301 + 49297) % 233280; return () => (a = (a * 9301 + 49297) % 233280) / 233280; };
const hue = h => { const f = n => { const k = (n + h * 12) % 12, c = 0.56 - 0.44 * Math.max(-1, Math.min(k - 3, 9 - k, 1)); return Math.round(c * 255).toString(16).padStart(2, '0'); }; return '#' + f(0) + f(8) + f(4); };
const NM = [['Красный', 'Red', '#e8382e'], ['Синий', 'Blue', '#2f7af0'], ['Зелёный', 'Green', '#35b558'], ['Жёлтый', 'Yellow', '#f2c81e'], ['Розовый', 'Pink', '#f060b4'], ['Оранжевый', 'Orange', '#f5862a'], ['Голубой', 'Cyan', '#30cde0'], ['Фиолетовый', 'Purple', '#9a5cf0'], ['Белый', 'White', '#f0f0f0'], ['Лайм', 'Lime', '#a8e040'], ['Бирюзовый', 'Teal', '#2ca89a'], ['Коричневый', 'Brown', '#a0683c']];
const G3 = window.G3 = window.G3 || {};
const TAU = 6.2832;

// ---------------------------------------------------------------- общая 2D-физика шаров: отрезки, круглые гвозди, шар о шар
function phys(W, h, t) {
  const B = W.B, gx = W.gx || 0, gy = W.gy === undefined ? -9.8 : W.gy, e0 = W.e === undefined ? 0.35 : W.e, hv = W.hv || 0.9, n = B.length;
  for (let i = 0; i < n; i++) { const b = B[i]; if (!b.on || b.fz) continue; b.vx += gx * h; b.vy += gy * h; if (W.drag) { const k = 1 - W.drag * h; b.vx *= k; b.vy *= k; } b.x += b.vx * h; b.y += b.vy * h; }
  const S = W.S || [], P = W.P || [];
  for (let i = 0; i < n; i++) { const b = B[i]; if (!b.on || b.fz) continue;
    for (let j = 0; j < S.length; j++) { const s = S[j]; if (s.off) continue; const th = s.th === undefined ? 0.06 : s.th, rr = b.r + th;
      if (s.lo === undefined || s.mv) { s.lo = Math.min(s.a[1], s.b[1]) - th; s.hi = Math.max(s.a[1], s.b[1]) + th; }
      if (b.y + b.r < s.lo || b.y - b.r > s.hi) continue;
      const ax = s.a[0], ay = s.a[1], dx = s.b[0] - ax, dy = s.b[1] - ay, L2 = dx * dx + dy * dy || 1e-9; let u = ((b.x - ax) * dx + (b.y - ay) * dy) / L2; u = u < 0 ? 0 : u > 1 ? 1 : u;
      const ex = b.x - ax - dx * u, ey = b.y - ay - dy * u, d2 = ex * ex + ey * ey; if (d2 >= rr * rr) continue;
      const d = Math.sqrt(d2) || 1e-6, nx = ex / d, ny = ey / d, svx = s.vx || 0, svy = s.vy || 0; b.x += nx * (rr - d); b.y += ny * (rr - d);
      const vn = (b.vx - svx) * nx + (b.vy - svy) * ny;
      if (vn < 0) { const e = s.e === undefined ? e0 : s.e; b.vx -= (1 + e) * vn * nx; b.vy -= (1 + e) * vn * ny;
        if (W.mu) { const tx = -ny, ty = nx, vt = (b.vx - svx) * tx + (b.vy - svy) * ty, k = Math.min(1, W.mu * h); b.vx -= vt * k * tx; b.vy -= vt * k * ty; }
        if (W.hit && vn < -hv) W.hit(b, 's', s, -vn, t, nx, ny); } }
    for (let j = 0; j < P.length; j++) { const p = P[j]; if (p.off) continue; const ex = b.x - p.x, ey = b.y - p.y, rr = b.r + p.r, d2 = ex * ex + ey * ey; if (d2 >= rr * rr) continue;
      const d = Math.sqrt(d2) || 1e-6, nx = ex / d, ny = ey / d; b.x += nx * (rr - d); b.y += ny * (rr - d); const vn = (b.vx - (p.vx || 0)) * nx + (b.vy - (p.vy || 0)) * ny;
      if (vn < 0) { const e = p.e === undefined ? e0 : p.e; b.vx -= (1 + e) * vn * nx; b.vy -= (1 + e) * vn * ny; if (W.hit && vn < -hv) W.hit(b, 'p', p, -vn, t, nx, ny); } } }
  if (W.bb !== false) { const eb = W.eb === undefined ? 0.6 : W.eb;
    for (let i = 0; i < n; i++) { const a = B[i]; if (!a.on || a.gh) continue; for (let j = i + 1; j < n; j++) { const b = B[j]; if (!b.on || b.gh) continue; const dx = b.x - a.x, dy = b.y - a.y, rr = a.r + b.r; if (dx > rr || dx < -rr || dy > rr || dy < -rr) continue;
        const d2 = dx * dx + dy * dy; if (d2 >= rr * rr || d2 < 1e-12) continue; if (a.fz && b.fz && !a.bob && !b.bob) continue;
        const d = Math.sqrt(d2), nx = dx / d, ny = dy / d, ma = a.fz ? 1e9 : (a.m || a.r * a.r), mb = b.fz ? 1e9 : (b.m || b.r * b.r), ka = mb / (ma + mb), kb = ma / (ma + mb), pen = rr - d;
        a.x -= nx * pen * ka; a.y -= ny * pen * ka; b.x += nx * pen * kb; b.y += ny * pen * kb;
        const rv = (b.vx - a.vx) * nx + (b.vy - a.vy) * ny; if (rv < 0) { const jn = -(1 + eb) * rv; a.vx -= jn * ka * nx; a.vy -= jn * ka * ny; b.vx += jn * kb * nx; b.vy += jn * kb * ny; if (W.hit2 && rv < -hv) W.hit2(a, b, -rv, t, nx, ny); } } } } }
// прогон: c = { dur, hz, maxB, ns, W, pre(t,h), post(t,h), snap(arr,t), tail }; игра ставит W.end = t, когда всё решилось
function run(Q, c) {
  const hz = c.hz || 240, fr = 60, h = 1 / hz, nf = Math.ceil(c.dur * fr) + 3, mb = c.maxB, ns = c.ns || 0, BX = new Float32Array(nf * mb * 3), ST = new Float32Array(nf * Math.max(1, ns)), W = c.W, tmp = new Float32Array(Math.max(1, ns));
  let f = 0, stop = c.dur; Q.end = -1; W.ev = W.ev || []; W.end = -1;
  for (let k = 0; k <= c.dur * hz; k++) { const t = k * h; if (t > stop) break; if (c.pre) c.pre(t, h); phys(W, h, t); if (c.post) c.post(t, h);
    if (Q.end < 0 && W.end >= 0) { Q.end = W.end; stop = Math.min(c.dur, Q.end + (c.tail || 3)); }
    if (k % (hz / fr) === 0) { for (let i = 0; i < mb; i++) { const b = W.B[i], q = (f * mb + i) * 3; if (b && b.on) { BX[q] = b.x; BX[q + 1] = b.y; BX[q + 2] = b.r; } } if (ns) { tmp.fill(0); c.snap(tmp, t); ST.set(tmp, f * ns); } f++; } }
  Q.BX = BX; Q.ST = ST; Q.nf = f; Q.fr = fr; Q.mb = mb; Q.ns = ns; Q.W = W; Q.ev = W.ev; Q.dur = Math.max(6, (f - 1) / fr); }
const fidx = (Q, t) => cl(Math.round(t * Q.fr), 0, Q.nf - 1);
const seg3 = (O, a, b, th, dep, col, mat, z) => { const L = Math.hypot(b[0] - a[0], b[1] - a[1]); O.push({ t: 'box', p: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, z || 0], size: [L + th, th * 2, dep], rot: [0, 0, Math.atan2(b[1] - a[1], b[0] - a[0])], col, mat: mat || 'plain', shadow: false }); };
// камера для игр в вертикальной плоскости: вписывает прямоугольник hw × hh вокруг (cx, cy)
function camV(cx, cy, hw, hh, vert, CO, t) { const asp = vert ? 9 / 16 : 16 / 9, tg = Math.tan(20 * Math.PI / 180), d = Math.max(hh / tg, hw / (tg * asp)) * 1.05 / CO.zoom, ya = 0.06 * Math.sin(t * 0.4) + CO.yaw; return { look: [cx, cy, 0], eye: [cx + Math.sin(ya) * d, cy + CO.pitch * d, Math.cos(ya) * d] }; }
// камера сверху под углом для игр на столе: вписывает круг радиуса rad вокруг (cx, 0, cz)
function camT(cx, cz, rad, vert, CO, t, el, spin) { const asp = vert ? 9 / 16 : 16 / 9, tg = Math.tan(20 * Math.PI / 180), d = rad / (tg * Math.min(1, asp)) * 1.08 / CO.zoom, e = cl((el === undefined ? 1.02 : el) + CO.pitch, 0.25, 1.5), ya = (spin || 0) * t + 0.05 * Math.sin(t * 0.37) + CO.yaw; return { look: [cx, 0, cz], eye: [cx + Math.sin(ya) * Math.cos(e) * d, Math.sin(e) * d, cz + Math.cos(ya) * Math.cos(e) * d] }; }
// искры от недавних событий: ev = [t, код, x, y]; map(x, y) -> мировая точка
function sparks(O, ev, t, map, every) { for (let i = ev.length - 1; i >= 0; i--) { const e = ev[i], dt = t - e[0]; if (dt < 0) continue; if (dt > 0.42) break; if (every && i % every) continue; const RS = rnd(i * 7 + 1), n = e[1] === -1 ? 14 : 5;
    for (let j = 0; j < n; j++) { const a = RS() * TAU, s = (1.2 + RS() * 3) * (e[1] === -1 ? 1.7 : 1), p = map(e[2] + Math.cos(a) * s * dt, e[3] + Math.sin(a) * s * dt, 2 * dt - 4 * dt * dt); O.push({ t: 'ball', p, r: 0.05 * (1 - dt / 0.42), col: e[1] === -1 ? '#ffffff' : '#ffe9a0', mat: 'glow', low: true }); } } }
const TT = (Q, o, T) => { Q.title = o.title || T[Q.mode][Q.en ? 1 : 0]; };

// ================================================================ ИГРА 2 · ГОНКА ПО ТРУБАМ
const TUBE_MODES = ['funnel', 'loops', 'fork', 'lift', 'boost', 'dark', 'water', 'portal', 'cliff', 'relay'];
const TUBE_T = { funnel: ['ГОНКА ЧЕРЕЗ ВОРОНКИ', 'FUNNEL RACE'], loops: ['ГОНКА ПО ПЕТЛЯМ', 'LOOP RACE'], fork: ['ЛЕВО ИЛИ ПРАВО?', 'LEFT OR RIGHT?'], lift: ['ГОНКА С ЛИФТАМИ', 'ELEVATOR RACE'], boost: ['ГОНКА С УСКОРИТЕЛЯМИ', 'BOOSTER RACE'],
  dark: ['КТО ВЫЙДЕТ ИЗ ТОННЕЛЯ ПЕРВЫМ?', 'WHO EXITS THE TUNNEL FIRST?'], water: ['ГОНКА ЧЕРЕЗ ВОДУ', 'WATER RACE'], portal: ['ГОНКА С ПОРТАЛАМИ', 'PORTAL RACE'], cliff: ['КТО НЕ УПАДЁТ В ОБРЫВ?', 'WHO SURVIVES THE CLIFF?'], relay: ['ЭСТАФЕТА ШАРОВ', 'MARBLE RELAY'] };
G3.tubes = {
  init(Q, seed, o) {
    const R = rnd(seed * 31 + 7), mode = TUBE_MODES[cl(o.mode | 0, 0, 9)], XW = 2.6, S = [], P = [], Z = [], PT = [], LF = [], KZ = [], BR = [], r = 0.2, ev = [];
    const seg = (x1, y1, x2, y2, k) => { const s = Object.assign({ a: [x1, y1], b: [x2, y2], th: 0.06, k: 0 }, k || {}); S.push(s); return s; };
    let y = 0, dir = R() < 0.5 ? 1 : -1, tun = null, hand = 0; const NL = { funnel: 14, loops: 12, fork: 12, lift: 11, boost: 16, dark: 10, water: 10, portal: 14, cliff: 13, relay: 12 }[mode];
    const ramp = (gap) => { const x0 = -dir * XW, x1 = dir * 1.75, y1 = y - 0.75;
      if (gap) { const u0 = 0.68, gw = gap / 4.35, xa = x0 + (x1 - x0) * (u0 - gw / 2), xb = x0 + (x1 - x0) * (u0 + gw / 2), ya = y - 0.75 * (u0 - gw / 2), yb = y - 0.75 * (u0 + gw / 2); seg(x0, y, xa, ya); seg(xb, yb, x1, y1); const xm = (xa + xb) / 2, ym = (ya + yb) / 2, hw = gap / 2 + 0.2; KZ.push({ x: xm, y: ym - 0.52, w: hw * 2, h: 0.3 }); seg(xm - hw, ym - 0.3, xm - hw, ym - 0.6, { k: 3 }); seg(xm + hw, ym - 0.3, xm + hw, ym - 0.6, { k: 3 }); BR.push(seg(xa, ya, xb, yb, { k: 2, off: 0, ph: R() * 2.7 })); }
      else seg(x0, y, x1, y1);
      return { x0, x1, y0: y, y1 }; };
    for (let i = 0; i < NL; i++) {
      if (mode === 'funnel' && i % 3 === 2) { seg(-XW, y + 0.25, -0.31, y - 0.8, { k: 1 }); seg(XW, y + 0.25, 0.31, y - 0.8, { k: 1 }); y -= 1.75; dir = R() < 0.5 ? 1 : -1; continue; }
      if (mode === 'fork' && i % 3 === 1) { const slow = R() < 0.5 ? -1 : 1; seg(-XW, y + 0.25, -0.33, y - 0.7, { k: 1 }); seg(XW, y + 0.25, 0.33, y - 0.7, { k: 1 }); seg(0, y - 1.25, -1.0, y - 1.8, { k: 1 }); seg(0, y - 1.25, 1.0, y - 1.8, { k: 1 });
        for (let j = 0; j < 6; j++) P.push({ x: slow * (1.15 + (j % 2) * 0.78 + (j > 1 && j < 4 ? 0.39 : 0)), y: y - 2.2 - (j >> 1) * 0.5, r: 0.09, e: 0.75 }); Z.push({ k: 'mark', x: -slow * 1.8, y: y - 2.4, w: 1.2, h: 1.0 }); y -= 3.7; dir = R() < 0.5 ? 1 : -1; continue; }
      if (mode === 'lift' && (i === 3 || i === 7)) { dir = 1; const q = ramp(), yt = q.y1 - 0.15, yb = yt - 3.0, xi = 1.3; seg(q.x1, q.y1, xi, yt, { k: 0 }); seg(xi, yt - 0.02, xi, yb + 0.62, { k: 3 }); seg(xi, yb - 0.05, XW, yb - 0.05, { k: 3 });
        const pl = seg(xi + 0.05, 0, XW, 0, { k: 2, mv: 1, th: 0.08, e: 0.05 }); LF.push({ s: pl, yt: yt - 0.45, yb: yb + 0.12, ph: R() * 4, T: 4.2 }); y = yb + 0.02; dir = -1; continue; }
      if (mode === 'water' && (i === 3 || i === 7)) { const q = ramp(), d2 = -dir, yf = q.y1 - 1.5; seg(dir * XW, yf, d2 * 1.9, yf, { k: 3 }); seg(d2 * 1.9, yf, d2 * 1.9, yf + 0.38, { k: 3 }); Z.push({ k: 'water', x: (dir * XW + d2 * 1.9) / 2, y: yf + 0.4, w: Math.abs(dir * XW - d2 * 1.9), h: 0.8, dir: d2 }); y = yf - 1.5; dir = -d2; continue; }
      const q = ramp(mode === 'cliff' && i % 2 === 1 && i > 0 ? 0.7 : 0);
      if (mode === 'loops') { const cx = q.x1 - dir * 0.1, cy = q.y1 - 0.55, n = 9, RR = 0.85, A0 = 0.25 * Math.PI, A1 = -0.42 * Math.PI; seg(dir * XW, q.y1 + 1.15, cx + dir * Math.cos(A0) * RR, cy + Math.sin(A0) * RR, { k: 1, th: 0.04, e: 0.1 });
        for (let j = 0; j < n; j++) { const a0 = A0 + (A1 - A0) * j / n, a1 = A0 + (A1 - A0) * (j + 1) / n; seg(cx + dir * Math.cos(a0) * RR, cy + Math.sin(a0) * RR, cx + dir * Math.cos(a1) * RR, cy + Math.sin(a1) * RR, { k: 1, th: 0.04, e: 0.1 }); } }
      if (mode === 'boost' && i % 2 === 1) Z.push({ k: 'boost', x: (q.x0 + q.x1) / 2, y: (q.y0 + q.y1) / 2 + 0.22, w: 1.7, h: 0.5, dx: dir * 0.985, dy: -0.17 });
      if (mode === 'dark' && i >= 3 && i <= 7) { if (!tun) tun = [y + 0.6, 0]; tun[1] = q.y1 - 0.9; for (let j = 0; j < 2; j++) P.push({ x: q.x0 + (q.x1 - q.x0) * (0.3 + 0.35 * j + R() * 0.1), y: q.y0 - 0.75 * (0.3 + 0.35 * j) - 0.02, r: 0.1, e: 0.9 }); }
      if (mode === 'portal' && (i === 2 || i === 5 || i === 8)) { const back = i === 5, u = 0.55, ax = q.x0 + (q.x1 - q.x0) * u, ay = q.y0 - 0.75 * u + 0.34; PT.push({ ax, ay, bx: (R() - 0.5) * 3, by: back ? ay + 2.6 : ay - 3.4, back, ph: R() * 2.4 }); }
      if (mode === 'relay' && i === 6) hand = q.y1 + 0.2;
      y -= mode === 'loops' ? 2.0 : 1.55; dir = -dir; }
    const yFin = y + 0.35, yBot = y - 2.3; seg(-XW, yBot, XW, yBot, { k: 3 }); seg(-XW, 3.2, -XW, yBot, { k: 3, th: 0.08 }); seg(XW, 3.2, XW, yBot, { k: 3, th: 0.08 });
    const NB = 8, B = [], teams = mode === 'relay' ? 4 : 0;
    for (let i = 0; i < NB; i++) { const tm = teams ? i % 4 : i, second = teams && i >= 4; B.push({ x: second ? -1.6 + (i - 4) * 0.45 : -1.6 + i * 0.45 + (R() - 0.5) * 0.1, y: second ? hand + 2.4 : 1.2 + R() * 1.2, vx: (R() - 0.5) * 1.5, vy: 0, r, m: 1, on: 1, fz: second ? 1 : 0, col: tm, still: 0, fin: -1, cd: 0, team: tm, second }); }
    if (teams) for (const b of B) if (b.second) { b.x = -1.5 + b.team * 1.0; b.y = hand - 0.45; b.gh = 1; }
    const W = { B, S, P, e: 0.28, eb: 0.55, mu: 0.45, ev }; let cam = 1.5, nfin = 0, lead = 0, hits = 0; const order = [];
    W.hit = (b, k, s, vn, t) => { if (vn > 2.2 && t - (b.lh || -1) > 0.12) { b.lh = t; hits++; ev.push([t, hits, b.x, b.y]); } };
    run(Q, { dur: 75, hz: 240, maxB: NB, ns: 6, W, tail: 3.2,
      pre(t, h) {
        for (const l of LF) { const u = ((t + l.ph) % l.T) / l.T, k = u < 0.4 ? 1 : u < 0.55 ? 1 - (u - 0.4) / 0.15 : u < 0.85 ? 0 : (u - 0.85) / 0.15, yy = l.yb + (l.yt - l.yb) * sm(k), s = l.s, vy = (yy + 0.14 - s.b[1]) / h; s.a[1] = yy - 0.14; s.b[1] = yy + 0.14; s.vy = Math.abs(vy) < 30 ? vy : 0; l.y = yy; }
        if (BR.length) { const one = B.filter(q => q.on && q.fin < 0).length <= 1; for (const s of BR) s.off = !one && ((t + s.ph) % 2.7) < 0.75 ? 1 : 0; }
        for (const b of B) { if (!b.on || b.fz) continue; b.cd -= h;
          for (const z of Z) { if (Math.abs(b.x - z.x) > z.w / 2 || Math.abs(b.y - z.y) > z.h / 2) continue;
            if (z.k === 'boost') { b.vx += z.dx * 26 * h; b.vy += z.dy * 26 * h; if (!b.bz || t - b.bz > 0.8) { ev.push([t, -2, b.x, b.y]); } b.bz = t; }
            else if (z.k === 'water') { const sub = cl((z.y + z.h / 2 - (b.y - b.r)) / (2 * b.r), 0, 1); b.vy += 21 * sub * h; const k = 1 - 3.2 * h; b.vx *= k; b.vy *= k; b.vx += z.dir * 5.5 * h; } }
          if (b.cd <= 0) for (const p of PT) { if (((t + p.ph) % 2.4) > 1.25) continue; if (Math.hypot(b.x - p.ax, b.y - p.ay) < 0.3) { b.x = p.bx; b.y = p.by; b.vx *= 0.4; b.vy = 0; b.cd = 1.2; ev.push([t, -2, p.bx, p.by]); break; } }
          for (const z of KZ) if (Math.abs(b.x - z.x) < z.w / 2 && Math.abs(b.y - z.y) < z.h / 2) { const left = B.filter(q => q.on && q.fin < 0).length; if (left > 1) { b.on = 0; ev.push([t, -1, b.x, b.y]); } else { b.y = z.y + 1.1; b.vy = 0; } }
          const sp = Math.hypot(b.vx, b.vy); b.still = sp < 0.25 ? b.still + h : 0; if (b.still > 1.6 && b.fin < 0) { b.still = 0; const z = KZ.find(z => Math.abs(b.x - z.x) < z.w / 2 && b.y > z.y && b.y < z.y + 1.0); if (z && B.filter(q => q.on && q.fin < 0).length > 1) { b.on = 0; ev.push([t, -1, b.x, b.y]); } else { b.vx += (R() - 0.5) * 3; b.vy += 2.2; } } }
      },
      post(t, h) { let ly = 1e9, li = lead;
        for (let i = 0; i < NB; i++) { const b = B[i]; if (!b.on) continue;
          if (teams && !b.second && !b.pass && b.y < hand) { b.pass = 1; const m = B[i + 4]; m.fz = 0; m.gh = 0; ev.push([t, -2, m.x, m.y]); }
          if (teams && !b.second && b.y < hand - 1.2) { b.on = 0; continue; }
          if (b.fin < 0 && b.y < yFin && (!teams || b.second)) { b.fin = nfin++; order.push(i); ev.push([t, -1, b.x, b.y]); if (W.end < 0) W.end = t; }
          if (b.fin < 0 && !b.fz && b.y < ly) { ly = b.y; li = i; } }
        if (nfin === 0) lead = li; if (ly > 1e8) ly = yBot + 1.2; const alive = B.filter(q => q.on && q.fin < 0 && !q.fz).length;
        if (W.end < 0 && alive === 1 && mode === 'cliff' && nfin === 0) { /* последний выживший всё равно должен доехать */ }
        if (W.end < 0 && t > 70) { W.end = t; order.push(lead); nfin++; }
        cam += (Math.max(ly, yBot + 2.2) - cam) * (1 - Math.exp(-2.6 * h)); this.c = cam; this.al = alive; },
      snap(a) { a[0] = nfin ? order[0] : lead; a[1] = this.c; a[2] = nfin; a[3] = this.al; for (let i = 0; i < LF.length && i < 2; i++) a[4 + i] = LF[i].y; } });
    Q.info = () => 'alive=' + B.filter(q => q.on).length; Q.BR = BR; Q.mode = mode; Q.Z = Z; Q.PT = PT; Q.LF = LF; Q.KZ = KZ; Q.tun = tun; Q.yFin = yFin; Q.yBot = yBot; Q.XW = XW; Q.win = order.length ? order[0] : lead; Q.teams = teams; Q.hand = hand; TT(Q, o, TUBE_T); },
  frame(Q, t, vert, CO, en) {
    const O = [], f = fidx(Q, t), mb = Q.mb, st = f * Q.ns, camY = Q.ST[st + 1], mode = Q.mode, XW = Q.XW, W = Q.W, dark = mode === 'dark', hh = vert ? 5.4 : 3.6, lo = camY - hh - 1.5, hi = camY + hh + 1.5; let hud = '', big = '';
    O.push({ t: 'box', p: [0, (3.2 + Q.yBot) / 2, -0.42], size: [XW * 2 + 0.5, 3.2 - Q.yBot + 0.6, 0.12], col: dark ? '#0d0e16' : '#1a1c2a', mat: 'plain', shadow: false });
    const KC = ['#d8dbe6', '#ffb347', '#4de0ff', '#5a5f78', '#5a5f78'];
    for (const s of W.S) { const y0 = Math.min(s.a[1], s.b[1]), y1 = Math.max(s.a[1], s.b[1]); if (y1 < lo || y0 > hi) continue; if (s.mv || s.ph !== undefined) continue; if (s.off) continue; seg3(O, s.a, s.b, s.th, 0.62, KC[s.k], 'plain', 0); }
    for (const s of Q.BR) { if (s.a[1] < lo || s.a[1] > hi) continue; const one = (Q.ST[st + 3] | 0) <= 1, u = (t + s.ph) % 2.7; if (!one && u < 0.75) continue; seg3(O, s.a, s.b, 0.05, 0.62, one ? '#35ff7a' : u > 2.25 ? '#ff5a3c' : '#4de0ff', 'glow', 0); }
    Q.LF.forEach((l, i) => { const yy = Q.ST[st + 4 + i], s = l.s; seg3(O, [s.a[0], yy - 0.14], [s.b[0], yy + 0.14], 0.08, 0.62, '#4de0ff', 'glow', 0); O.push({ t: 'box', p: [(s.a[0] + s.b[0]) / 2, (yy + l.yb) / 2 - 0.3, -0.2], size: [0.1, Math.max(0.05, yy - l.yb + 0.3), 0.1], col: '#8a90a8', mat: 'plain', shadow: false }); });
    for (const p of W.P) if (p.y > lo && p.y < hi) O.push({ t: 'ball', p: [p.x, p.y, 0], r: [p.r, p.r, 0.3], col: '#ffcc33', mat: 'plain', low: true });
    for (const z of Q.Z) { if (z.y < lo || z.y > hi) continue;
      if (z.k === 'boost') for (let j = 0; j < 4; j++) { const u = ((t * 1.6 + j / 4) % 1) - 0.5; O.push({ t: 'box', p: [z.x + z.dx * u * z.w, z.y - 0.2 + z.dy * u * z.w, -0.3], size: [0.09, 0.34, 0.05], rot: [0, 0, Math.atan2(z.dy, z.dx) + 0.6], col: '#35ff7a', mat: 'glow', shadow: false }); }
      else if (z.k === 'water') { O.push({ t: 'box', p: [z.x, z.y, -0.2], size: [z.w, z.h, 0.3], col: '#1d6fd8', mat: 'plain', shadow: false }); O.push({ t: 'box', p: [z.x, z.y - 0.13, 0.34], size: [z.w, z.h - 0.26, 0.06], col: '#2f8cf0', mat: 'plain', shadow: false });
        for (let j = 0; j < 6; j++) { const u = ((t * 0.35 + j / 6) % 1) - 0.5; O.push({ t: 'box', p: [z.x + z.dir * u * z.w * 0.94, z.y + z.h / 2 - 0.02, 0.36], size: [0.5, 0.04, 0.05], col: '#bfe6ff', mat: 'glow', shadow: false }); } }
      }
    for (const z of Q.KZ) if (z.y > lo && z.y < hi) O.push({ t: 'box', p: [z.x, z.y, 0], size: [z.w, 0.16, 0.6], col: '#ff3b30', mat: 'glow', shadow: false });
    for (const p of Q.PT) { const on = ((t + p.ph) % 2.4) <= 1.25; for (const [x, y, c] of [[p.ax, p.ay, p.back ? '#ff5a3c' : '#4d9bff'], [p.bx, p.by, p.back ? '#ffb199' : '#b8d8ff']]) { if (y < lo || y > hi) continue; for (let j = 0; j < 10; j++) { const a = j / 10 * TAU + t * 3; O.push({ t: 'ball', p: [x + Math.cos(a) * 0.33, y + Math.sin(a) * 0.33, -0.1], r: on ? 0.07 : 0.035, col: c, mat: on ? 'glow' : 'plain', low: true }); } } }
    // финиш
    for (let j = 0; j < 12; j++) O.push({ t: 'box', p: [-XW + (j + 0.5) * XW / 6, Q.yFin, -0.33], size: [XW / 6, 0.22, 0.05], col: j % 2 ? '#ffffff' : '#20222e', mat: 'plain', shadow: false });
    if (Q.teams) for (let j = 0; j < 12; j++) O.push({ t: 'box', p: [-XW + (j + 0.5) * XW / 6, Q.hand, -0.33], size: [XW / 6, 0.1, 0.05], col: j % 2 ? '#ffcc33' : '#20222e', mat: 'plain', shadow: false });
    let inTun = 0;
    for (let i = 0; i < mb; i++) { const q = (f * mb + i) * 3, r = Q.BX[q + 2]; if (r <= 0) continue; const x = Q.BX[q], y = Q.BX[q + 1], b = W.B[i], col = NM[b.col][2];
      if (dark && Q.tun && y < Q.tun[0] && y > Q.tun[1]) inTun++;
      for (let j = 2; j <= 8; j += 2) { const q2 = ((f - j) * mb + i) * 3; if (f - j < 0 || Q.BX[q2 + 2] <= 0) break; if (Math.hypot(Q.BX[q2] - x, Q.BX[q2 + 1] - y) > 1.5) break; O.push({ t: 'ball', p: [Q.BX[q2], Q.BX[q2 + 1], -0.05], r: r * (0.75 - j * 0.07), col, mat: dark ? 'glow' : 'plain', low: true }); }
      O.push({ t: 'ball', p: [x, y, 0], r, col, mat: dark ? 'glow' : 'plain' }); }
    if (dark && Q.tun) { O.push({ t: 'box', p: [0, (Q.tun[0] + Q.tun[1]) / 2, 0.5], size: [XW * 2 + 0.3, Q.tun[0] - Q.tun[1], 0.1], col: '#07070c', mat: 'plain', shadow: false }); for (let j = 0; j < 7; j++) O.push({ t: 'box', p: [-XW + 0.4 + j * 0.8, Q.tun[0] - 0.12, 0.58], size: [0.5, 0.1, 0.04], col: '#ffcc33', mat: 'glow', shadow: false }, { t: 'box', p: [-XW + 0.4 + j * 0.8, Q.tun[1] + 0.12, 0.58], size: [0.5, 0.1, 0.04], col: '#ffcc33', mat: 'glow', shadow: false }); }
    sparks(O, Q.ev, t, (x, y, z) => [x, y, z * 0.3], 2);
    const c = camV(0, camY - (vert ? 0.6 : 0.3), XW + 0.25, hh, vert, CO, t), T = en ? 1 : 0, nfin = Q.ST[st + 2], li = Q.ST[st] | 0, nm = NM[W.B[li].col][T].toUpperCase(), done = Q.end >= 0 && t >= Q.end;
    if (done) big = (Q.teams ? (T ? 'TEAM ' : 'КОМАНДА: ') : (T ? 'WINNER: ' : 'ПОБЕДИЛ: ')) + NM[W.B[Q.win].col][T].toUpperCase();
    else if (dark && inTun >= 3) hud = T ? 'WHO IS FIRST?' : 'КТО ВЫЙДЕТ ПЕРВЫМ?';
    else if (mode === 'cliff') hud = (T ? 'LEFT: ' : 'ОСТАЛОСЬ: ') + (Q.ST[st + 3] | 0);
    else hud = (T ? 'LEADER: ' : 'ЛИДЕР: ') + nm;
    return { O, sh: [], eye: c.eye, look: c.look, hud, big, sky: 'night', ground: null, amb: dark ? [0.5, 0.5, 0.62] : [0.86, 0.86, 0.95] }; } };
// ================================================================ ИГРА 3 · ПЛИНКО
const PL_MODES = ['prize', 'out', 'mult', 'bomb', 'move', 'giant', 'narrow', 'teams', 'jackpot', 'double'];
const PL_T = { prize: ['СКОЛЬКО НАБЕРУТ 40 ШАРОВ?', 'HOW MUCH WILL 40 BALLS WIN?'], out: ['КРАСНАЯ ЯЧЕЙКА — ВЫЛЕТ', 'RED SLOT = OUT'], mult: ['ШАРЫ УМНОЖАЮТСЯ', 'BALLS MULTIPLY'], bomb: ['ПЛИНКО С БОМБАМИ', 'PLINKO WITH BOMBS'], move: ['ГВОЗДИ ДВИГАЮТСЯ', 'MOVING PEGS'],
  giant: ['ГИГАНТ ЛОМАЕТ ГВОЗДИ', 'THE GIANT BREAKS THE PEGS'], narrow: ['КТО УПАДЁТ ПЕРВЫМ?', 'WHO DROPS FIRST?'], teams: ['КРАСНЫЕ ПРОТИВ СИНИХ', 'RED VS BLUE'], jackpot: ['ПОПАДИ В ДЖЕКПОТ', 'HIT THE JACKPOT'], double: ['ДВОЙНОЕ ПОЛЕ', 'DOUBLE BOARD'] };
G3.plinko = {
  init(Q, seed, o) {
    const R = rnd(seed * 37 + 11), mode = PL_MODES[cl(o.mode | 0, 0, 9)], ev = [], S = [], P = [], B = [], r = 0.17, HW = mode === 'narrow' ? 1.3 : 2.6, DX = 0.65, DY = 0.6;
    const seg = (x1, y1, x2, y2, k) => { const s = Object.assign({ a: [x1, y1], b: [x2, y2], th: 0.05 }, k || {}); S.push(s); return s; };
    const field = (y0, rows) => { for (let j = 0; j < rows; j++) { const off = j % 2 ? DX / 2 : 0, n = Math.floor((HW * 2 - 0.3 - off * 2) / DX); let mx = 0; for (let i = 0; i <= n; i++) { const x = -n * DX / 2 + i * DX; if (Math.abs(x) > HW - 0.55) continue; mx = Math.max(mx, Math.abs(x)); P.push({ x, x0: x, y: y0 - j * DY, r: 0.07, e: 0.55, row: j }); }
        const g = HW - mx - 0.07; if (g > 0.62) for (const sx of [-1, 1]) P.push({ x: sx * (HW + 0.03), x0: sx * (HW + 0.03), y: y0 - j * DY, r: Math.min(0.28, g - 0.44), e: 0.4, row: j, wall: 1 }); } return y0 - rows * DY; };
    const rows = mode === 'narrow' ? 56 : mode === 'double' ? 8 : 10, NBIN = mode === 'narrow' ? 4 : mode === 'jackpot' ? 9 : 8; let yb = field(0, rows), y2 = 0;
    if (mode === 'double') { const n = 4, cw = HW * 2 / n; for (let i = 0; i < n; i++) { const xl = -HW + i * cw, xc = xl + cw / 2; seg(xl, yb - 0.05, xc - 0.3, yb - 0.7, { e: 0.2 }); seg(xl + cw, yb - 0.05, xc + 0.3, yb - 0.7, { e: 0.2 }); } y2 = yb - 1.5; yb = field(y2, 8); }
    const bw = HW * 2 / NBIN, yFloor = yb - 1.6; for (let i = 0; i <= NBIN; i++) seg(-HW + i * bw, yb - 0.1, -HW + i * bw, yFloor, { e: 0.15 }); seg(-HW, yFloor, HW, yFloor, { e: 0.1 }); seg(-HW, 2.6, -HW, yFloor, { th: 0.08 }); seg(HW, 2.6, HW, yFloor, { th: 0.08 });
    const VAL = { prize: [100, 20, 5, 1, 1, 5, 20, 100], move: [100, 20, 5, 1, 1, 5, 20, 100], teams: [50, 10, 5, 1, 1, 5, 10, 50], bomb: [10, 10, 10, 10, 10, 10, 10, 10], giant: [1, 1, 1, 1, 1, 1, 1, 1], double: [100, 20, 5, 1, 1, 5, 20, 100], out: [0, 1, 0, 1, 1, 0, 1, 0], mult: [0, 2, 2, 3, 3, 2, 2, 0], jackpot: [0, 0, 0, 0, 1, 0, 0, 0, 0], narrow: [1, 1, 1, 1] }[mode];
    if (mode === 'bomb') { const c = P.filter(p => p.row > 1 && p.row < 9 && Math.abs(p.x) < 2 && !p.wall); for (let i = 0; i < 8; i++) c[Math.floor(R() * c.length)].bomb = 1; }
    const NB = { prize: 40, out: 9, mult: 150, bomb: 40, move: 30, giant: 26, narrow: 8, teams: 32, jackpot: 50, double: 24 }[mode];
    const spawn = (i, t) => { const b = B[i]; b.on = 1; b.bin = -1; b.x = mode === 'narrow' ? -0.9 + (i % 8) * 0.26 : (R() - 0.5) * (mode === 'jackpot' ? 1.2 : 3.6); b.y = 1.3 + R() * 0.5 + (mode === 'out' ? R() * 0.9 : 0); b.vx = (R() - 0.5) * 0.6; b.vy = 0; b.t0 = t; };
    for (let i = 0; i < NB; i++) B.push({ x: 0, y: 99, vx: 0, vy: 0, r, on: 0, bin: -1, col: mode === 'teams' ? i % 2 : mode === 'out' || mode === 'narrow' ? i : -1, hue: R(), still: 0 });
    if (mode === 'giant') { B[0].r = 0.5; B[0].m = 9; B[0].col = 3; }
    const W = { B, S, P, e: 0.45, eb: 0.5, mu: 0.3, ev, hv: 1.2 }; let score = 0, sc2 = 0, cnt = 0, next = 0, tNext = 1.0, round = 1, tRound = 0, alive = NB, win = -1, live = 0, hits = 0, lead = 0, cam = 0;
    const gap = { prize: 0.45, bomb: 0.3, move: 0.45, giant: 0.3, teams: 0.34, jackpot: 0.3, double: 0.5 }[mode] || 0;
    if (mode === 'out' || mode === 'narrow') { for (let i = 0; i < NB; i++) spawn(i, 0); next = NB; } if (mode === 'mult') { for (let i = 0; i < 4; i++) spawn(i, 0); next = 4; live = 4; }
    W.hit = (b, k, p, vn, t) => { if (k !== 'p') return; if (t - (b.lh || -1) > 0.1) { b.lh = t; hits++; ev.push([t, hits, b.x, b.y]); }
      if (p.bomb) { p.off = 1; cnt++; ev.push([t, -1, p.x, p.y]); for (const q of P) if (!q.off && !q.bomb && !q.wall && Math.hypot(q.x - p.x, q.y - p.y) < 0.75) q.off = 1; for (const c of B) { if (!c.on) continue; const dx = c.x - p.x, dy = c.y - p.y, d = Math.hypot(dx, dy) || 1; if (d < 1.6) { c.vx += dx / d * 7 * (1.6 - d); c.vy += dy / d * 7 * (1.6 - d) + 2; } } }
      else if (mode === 'giant' && b === B[0] && !p.wall) { p.off = 1; cnt++; ev.push([t, -2, p.x, p.y]); } };
    run(Q, { dur: mode === 'mult' ? 40 : mode === 'jackpot' ? 46 : 60, hz: mode === 'mult' ? 120 : 240, maxB: NB, ns: 8, W, tail: 3.2,
      pre(t, h) {
        if (mode === 'move') for (const p of P) { if (p.wall) continue; const w = (p.row % 2 ? 1 : -1) * 0.22, nx = p.x0 + w * Math.sin(t * 1.7 + p.row * 0.7); p.vx = (nx - p.x) / h; p.x = nx; }
        if (gap && next < NB && t >= tNext) { spawn(next++, t); tNext = t + gap * (mode === 'giant' && next === 1 ? 6 : 1); }
        for (const b of B) { if (!b.on || b.bin >= 0) continue; const sp = Math.hypot(b.vx, b.vy); b.still = sp < 0.2 ? b.still + h : 0; if (b.still > 1.2) { b.still = 0; b.vx += (R() - 0.5) * 2.5; b.vy += 1.5; } } },
      post(t, h) { let ly = 1e9, moving = 0, sumy = 0, ny = 0;
        for (let i = 0; i < NB; i++) { const b = B[i]; if (!b.on) continue;
          if (b.bin < 0) { moving++; sumy += b.y; ny++; if (b.y < ly) { ly = b.y; lead = i; }
            if (b.y < yb - 0.35 || (b.r > 0.3 && b.y < yb + 0.75)) { const k = cl(Math.floor((b.x + HW) / bw), 0, NBIN - 1), v = VAL[k]; b.bin = k; b.tb = t;
              if (mode === 'teams') { if (b.col) sc2 += v; else score += v; } else if (mode === 'jackpot') { if (v) { score++; ev.push([t, -1, b.x, b.y]); } }
              else if (mode === 'narrow') { if (win < 0) { win = i; W.end = t; ev.push([t, -1, b.x, b.y]); } }
              else if (mode === 'mult') { b.on = 0; live--; ev.push([t, v ? -2 : 0, b.x, b.y]); for (let j = 0, m = 0; j < NB && m < v; j++) if (!B[j].on && live < NB) { spawn(j, t); B[j].y += m * 0.4; live++; m++; } if (live <= 0) { spawn(0, t); spawn(1, t); live = 2; } if (live >= NB - 2 && W.end < 0) W.end = t; }
              else if (mode !== 'out') score += v; } }
          else if (mode !== 'out' && b.r < 0.3 && t - b.tb > (mode === 'jackpot' && VAL[b.bin] ? 2.5 : 1.0)) b.on = 0; }
        if (mode === 'out' && W.end < 0 && (moving === 0 || t - tRound > 11)) { const outs = B.filter(b => b.on && b.bin >= 0 && !VAL[b.bin]), safe = B.filter(b => b.on && !(b.bin >= 0 && !VAL[b.bin]));
          if (!this.w) { this.w = t + 1.2; } else if (t >= this.w) { this.w = 0; if (safe.length >= 1) for (const b of outs) { b.on = 0; ev.push([t, -1, b.x, b.y]); } const left = B.filter(b => b.on); alive = left.length;
            if (alive <= 1) { win = B.indexOf(left[0]); W.end = t; } else { round++; tRound = t; for (const b of left) spawn(B.indexOf(b), t); } } }
        if (gap && W.end < 0 && next >= NB && moving === 0) W.end = t;
        if (W.end < 0 && t > (mode === 'mult' ? 36 : mode === 'jackpot' ? 42 : 56)) { W.end = t; if (mode === 'out') { const left = B.filter(b => b.on); win = B.indexOf(left[0]); } }
        const ty = mode === 'narrow' ? ly : mode === 'double' ? (ny ? Math.max(yb + 2.6, Math.min(-2.2, sumy / ny)) : yb + 2.6) : 0; cam += (ty - cam) * (1 - Math.exp(-2.2 * h)); this.c = cam; },
      snap(a) { a[0] = score; a[1] = sc2; a[2] = cnt; a[3] = mode === 'mult' ? live : alive; a[4] = round; a[5] = this.c; a[6] = lead; a[7] = next; } });
    Q.mode = mode; Q.HW = HW; Q.yb = yb; Q.yFloor = yFloor; Q.VAL = VAL; Q.NBIN = NBIN; Q.bw = bw; Q.win = win; Q.fin = [score, sc2, cnt]; Q.info = () => 'score=' + score + ':' + sc2 + ' cnt=' + cnt + ' win=' + win + ' live=' + live; TT(Q, o, PL_T); Q.PS = null;
    if (mode === 'bomb' || mode === 'giant') { /* время исчезновения гвоздей: из событий */ } },
  frame(Q, t, vert, CO, en) {
    const O = [], labels = [], f = fidx(Q, t), mb = Q.mb, st = f * Q.ns, mode = Q.mode, HW = Q.HW, W = Q.W, T = en ? 1 : 0, S = Q.ST, yb = Q.yb; let hud = '', big = '';
    O.push({ t: 'box', p: [0, (2.6 + Q.yFloor) / 2, -0.4], size: [HW * 2 + 0.4, 2.6 - Q.yFloor + 0.5, 0.1], col: '#171927', mat: 'plain', shadow: false });
    for (const s of W.S) { if (s.off) continue; seg3(O, s.a, s.b, s.th, 0.5, '#5a5f78', 'plain', 0); }
    // гвозди: сломанные и взорванные исчезают в момент своего события
    if (!Q.PS) { Q.PS = new Map(); if (mode === 'bomb' || mode === 'giant') for (const e of Q.ev) if (e[1] < 0) for (const p of W.P) { if (!p.off || Q.PS.has(p)) continue; if (Math.hypot(p.x - e[2], p.y - e[3]) < (mode === 'bomb' ? 0.76 : 0.02)) Q.PS.set(p, e[0]); } }
    for (const p of W.P) { if (p.off && t >= (Q.PS.get(p) === undefined ? 1e9 : Q.PS.get(p))) continue; const x = mode === 'move' && !p.wall ? p.x0 + (p.row % 2 ? 1 : -1) * 0.22 * Math.sin(t * 1.7 + p.row * 0.7) : p.x; O.push({ t: 'ball', p: [x, p.y, 0], r: p.bomb ? [0.13, 0.13, 0.2] : [p.r, p.r, 0.26], col: p.bomb ? '#ff3b30' : p.wall ? '#5a5f78' : '#d8dbe6', mat: p.bomb ? 'glow' : 'plain', low: true }); }
    const BC = { out: (i, v) => v ? '#2fbf5a' : '#ff3b30', mult: (i, v) => v ? '#2fbf5a' : '#ff3b30', jackpot: (i, v) => v ? '#ffcc33' : null }[mode];
    for (let i = 0; i < Q.NBIN; i++) { const x = -HW + (i + 0.5) * Q.bw, v = Q.VAL[i], c = BC ? BC(i, v) : (v >= 50 ? '#ffcc33' : v >= 10 ? '#4de0ff' : null); if (c) O.push({ t: 'box', p: [x, Q.yFloor + 0.04, 0], size: [Q.bw - 0.12, 0.1, 0.5], col: c, mat: 'glow', shadow: false });
      const txt = mode === 'out' ? (v ? '' : '✖') : mode === 'mult' ? '×' + v : mode === 'jackpot' ? (v ? '★' : '') : mode === 'narrow' || mode === 'giant' || mode === 'bomb' ? '' : String(v); if (txt) labels.push([[x, Q.yFloor - 0.42, 0.3], txt, '', 1, mode === 'out' || (mode === 'mult' && !v) ? '#ff6a5a' : '#ffffff']); }
    for (let i = 0; i < mb; i++) { const q = (f * mb + i) * 3, r = S ? Q.BX[q + 2] : 0; if (r <= 0) continue; const b = W.B[i]; O.push({ t: 'ball', p: [Q.BX[q], Q.BX[q + 1], 0], r, col: b.col >= 0 ? NM[b.col][2] : hue(b.hue), mat: 'plain', low: mb > 60 }); }
    sparks(O, Q.ev, t, (x, y, z) => [x, y, z * 0.3], mode === 'mult' ? 4 : 2);
    const follow = mode === 'narrow' || mode === 'double', hh = follow ? (vert ? 5.0 : 3.4) : (2.6 - Q.yFloor) / 2 + 0.9, cy = follow ? S[st + 5] - 0.3 : (1.8 + Q.yFloor) / 2 - 0.1, c = camV(0, cy, follow && mode === 'narrow' ? 2.7 : HW + 0.3, hh, vert, CO, t), done = Q.end >= 0 && t >= Q.end;
    if (mode === 'prize' || mode === 'move' || mode === 'double') { hud = (T ? 'SCORE: ' : 'СЧЁТ: ') + S[st]; if (done) big = (T ? 'TOTAL: ' : 'ИТОГО: ') + Q.fin[0]; }
    else if (mode === 'out') { hud = (T ? 'ROUND ' : 'РАУНД ') + S[st + 4] + (T ? ' · LEFT: ' : ' · ОСТАЛОСЬ: ') + S[st + 3]; if (done && Q.win >= 0) big = (T ? 'WINNER: ' : 'ПОБЕДИЛ: ') + NM[Q.win][T].toUpperCase(); }
    else if (mode === 'mult') { hud = (T ? 'BALLS: ' : 'ШАРОВ: ') + S[st + 3]; if (done) big = S[st + 3] + '!'; }
    else if (mode === 'bomb') { hud = (T ? 'EXPLOSIONS: ' : 'ВЗРЫВОВ: ') + S[st + 2]; if (done) big = T ? 'BOOM!' : 'БУМ!'; }
    else if (mode === 'giant') { hud = (T ? 'PEGS BROKEN: ' : 'СЛОМАНО ГВОЗДЕЙ: ') + S[st + 2]; if (done) big = (T ? 'BROKEN: ' : 'СЛОМАНО: ') + Q.fin[2]; }
    else if (mode === 'narrow') { if (done && Q.win >= 0) big = (T ? 'WINNER: ' : 'ПОБЕДИЛ: ') + NM[Q.win][T].toUpperCase(); else hud = (T ? 'LEADER: ' : 'ЛИДЕР: ') + NM[S[st + 6] | 0][T].toUpperCase(); }
    else if (mode === 'teams') { hud = (T ? 'RED ' : 'КРАСНЫЕ ') + S[st] + ' : ' + S[st + 1] + (T ? ' BLUE' : ' СИНИЕ'); if (done) big = Q.fin[0] === Q.fin[1] ? (T ? 'DRAW' : 'НИЧЬЯ') : Q.fin[0] > Q.fin[1] ? (T ? 'RED WINS!' : 'ПОБЕДИЛИ КРАСНЫЕ!') : (T ? 'BLUE WINS!' : 'ПОБЕДИЛИ СИНИЕ!'); }
    else if (mode === 'jackpot') { hud = (T ? 'JACKPOTS: ' : 'ДЖЕКПОТОВ: ') + S[st] + ' / ' + S[st + 7]; if (done) big = (T ? 'JACKPOTS: ' : 'ДЖЕКПОТОВ: ') + Q.fin[0]; }
    return { O, labels, eye: c.eye, look: c.look, hud, big, sky: 'night', ground: null }; } };
// горизонтальное кольцо из брусков (борта арен и ступени воронки)
function hring(O, cx, y, cz, r, th, hgt, n, col, mat) { const seg = TAU * (r + th / 2) / n * 1.05; for (let i = 0; i < n; i++) { const a = (i + 0.5) / n * TAU; O.push({ t: 'box', p: [cx + Math.cos(a) * r, y, cz + Math.sin(a) * r], size: [th, hgt, seg], rot: [-a, 0, 0], col: typeof col === 'function' ? col(i / n) : col, mat: mat || 'plain', shadow: false }); } }
const lastAlive = (B, f) => { let n = 0, w = -1; for (let i = 0; i < B.length; i++) if (B[i].on && !B[i].fall && (!f || f(B[i]))) { n++; w = i; } return [n, w]; };

// ================================================================ ИГРА 4 · ВОРОНКА
const FN_MODES = ['last', 'two', 'speed', 'twin', 'magnet', 'shrink', 'wind', 'weight', 'reverse', 'three'];
const FN_T = { last: ['КТО УПАДЁТ ПОСЛЕДНИМ?', 'WHO FALLS LAST?'], two: ['КРАСНЫЕ ПРОТИВ СИНИХ', 'RED VS BLUE'], speed: ['ВОРОНКА РАЗГОНЯЕТСЯ', 'THE FUNNEL SPEEDS UP'], twin: ['ЛЕВАЯ ИЛИ ПРАВАЯ ВОРОНКА?', 'LEFT OR RIGHT FUNNEL?'], magnet: ['В ЦЕНТРЕ — МАГНИТ', 'A MAGNET IN THE CENTRE'],
  shrink: ['ВОРОНКА СУЖАЕТСЯ', 'THE FUNNEL SHRINKS'], wind: ['ВОРОНКА И ВЕТЕР', 'FUNNEL IN THE WIND'], weight: ['ТЯЖЁЛЫЕ ИЛИ ЛЁГКИЕ?', 'HEAVY OR LIGHT?'], reverse: ['ВОРОНКА КРУТИТСЯ НАЗАД', 'THE FUNNEL REVERSES'], three: ['ФИНАЛ ТРОИХ', 'THE FINAL THREE'] };
G3.funnel = {
  init(Q, seed, o) {
    const R = rnd(seed * 41 + 3), mode = FN_MODES[cl(o.mode | 0, 0, 9)], ev = [], B = [], twin = mode === 'twin', RO = twin ? 2.25 : 4.0, CX = twin ? [-2.4, 2.4] : [0], NB = mode === 'two' ? 16 : 12, teams = mode === 'two' ? 2 : 0;
    for (let i = 0; i < NB; i++) { const side = twin ? i % 2 : 0, heavy = mode === 'weight' && i < 4, a = R() * TAU, d = RO * (0.55 + R() * 0.35), r = heavy ? 0.34 : mode === 'weight' ? 0.17 : twin ? 0.2 : 0.24, v = Math.sqrt(3.4 * d) * (0.8 + R() * 0.35);
      B.push({ x: CX[side] + Math.cos(a) * d, y: Math.sin(a) * d, vx: -Math.sin(a) * v, vy: Math.cos(a) * v, r, m: r * r, on: 1, side, heavy, col: teams ? i % 2 : i % 12, team: teams ? i % 2 : twin ? side : heavy ? 0 : 1, out: -1 }); }
    const W = { B, S: [], P: [], gy: 0, eb: 0.92, ev, hv: 0.8 }; let hole = 0.42, Ro = RO, sgn = 1, win = -1, wteam = -1, hits = 0, left = NB, three = 0; const cnt = [0, 0];
    W.hit2 = (a, b, v, t) => { if (t - (a.lh || -1) > 0.1) { a.lh = t; hits++; ev.push([t, hits, (a.x + b.x) / 2, (a.y + b.y) / 2]); } };
    run(Q, { dur: 62, hz: 240, maxB: NB, ns: 8, W, tail: 3.4,
      pre(t, h) { const gk0 = mode === 'speed' ? 3.4 * (1 + t / 9) : 3.4, mag = mode === 'magnet' && (t % 4.5) > 3.3 ? 3.2 : 1, wa = t * 0.5, wx = mode === 'wind' ? Math.cos(wa) * 0.9 : 0, wy = mode === 'wind' ? Math.sin(wa) * 0.9 : 0;
        if (mode === 'shrink') Ro = Math.max(1.3, RO - t * 0.13); if (mode === 'reverse') sgn = Math.floor(t / 5) % 2 ? -1 : 1; if (three) hole = Math.min(0.95, hole + 0.12 * h);
        for (const b of B) { if (!b.on) continue; const cx = CX[b.side], dx = b.x - cx, dy = b.y, d = Math.hypot(dx, dy) || 1e-6, nx = dx / d, ny = dy / d, gk = gk0 * mag * (three ? 1.5 : 1), dr = (b.heavy ? 0.1 : mode === 'weight' ? 0.115 : mode === 'wind' ? 0.1 : mode === 'reverse' ? 0.06 : 0.115) * (mode === 'speed' ? 1 + t / 14 : 1);
          b.vx += (-nx * gk + wx) * h; b.vy += (-ny * gk + wy) * h; if (mode === 'speed') { b.vx += -ny * 0.5 * h; b.vy += nx * 0.5 * h; } if (mode === 'reverse') { b.vx += -ny * sgn * 1.1 * h; b.vy += nx * sgn * 1.1 * h; }
          const k = 1 - dr * h; b.vx *= k; b.vy *= k;
          if (d > Ro - b.r) { b.x = cx + nx * (Ro - b.r); b.y = ny * (Ro - b.r); const vn = b.vx * nx + b.vy * ny; if (vn > 0) { b.vx -= 1.6 * vn * nx; b.vy -= 1.6 * vn * ny; } }
          if (d < hole) { b.on = 0; b.out = t; left--; ev.push([t, -1, b.x, b.y]); } } },
      post(t) { if (W.end >= 0) return; cnt[0] = cnt[1] = 0; let n = 0, w = -1; for (let i = 0; i < NB; i++) if (B[i].on) { n++; w = i; cnt[B[i].team]++; }
        if (mode === 'three' && n <= 3 && !three) { three = t; ev.push([t, -1, 0, 0]); }
        if (teams || twin || mode === 'weight') { if (cnt[0] === 0 || cnt[1] === 0) { wteam = cnt[0] ? 0 : 1; W.end = t; } } else if (n <= 1) { win = w; W.end = t; }
        if (W.end < 0 && t > 57) { W.end = t; let best = -1; for (let i = 0; i < NB; i++) if (B[i].on) { const d = Math.hypot(B[i].x - CX[B[i].side], B[i].y); if (d > best) { best = d; win = i; } } wteam = win >= 0 ? B[win].team : 0; } },
      snap(a, t) { a[0] = left; a[1] = cnt[0]; a[2] = cnt[1]; a[3] = Ro; a[4] = hole; a[5] = three ? 1 : 0; a[6] = sgn; } });
    Q.mode = mode; Q.CX = CX; Q.RO = RO; Q.win = win; Q.wteam = wteam; Q.teams = teams; Q.twin = twin; Q.info = () => 'win=' + win + ' team=' + wteam + ' left=' + left; TT(Q, o, FN_T); },
  frame(Q, t, vert, CO, en) {
    const O = [], f = fidx(Q, t), mb = Q.mb, st = f * Q.ns, S = Q.ST, mode = Q.mode, W = Q.W, T = en ? 1 : 0, Ro = S[st + 3], hole = S[st + 4], SL = 0.42, done = Q.end >= 0 && t >= Q.end; let hud = '', big = '';
    for (const cx of Q.CX) { const n = Q.twin ? 6 : 9; for (let i = 0; i < n; i++) { const r0 = hole + (Ro - hole) * i / n, r1 = hole + (Ro - hole) * (i + 1) / n, rm = (r0 + r1) / 2; hring(O, cx, SL * rm - 0.12, 0, rm, (r1 - r0) * 1.04, 0.16, Math.round(10 + rm * 9), i % 2 ? '#2a3350' : '#35406a'); }
      hring(O, cx, SL * Ro + 0.12, 0, Ro + 0.1, 0.2, 0.5, Math.round(14 + Ro * 9), u => hue((u + t * 0.02) % 1));
      O.push({ t: 'ball', p: [cx, SL * hole - 0.3, 0], r: [hole, 0.05, hole], col: mode === 'magnet' && (t % 4.5) > 3.3 ? '#ff3b30' : '#05050a', mat: mode === 'magnet' && (t % 4.5) > 3.3 ? 'glow' : 'plain', low: true }); }
    if (mode === 'wind') { const wa = t * 0.5, R2 = Q.RO + 0.9; for (let j = 0; j < 3; j++) O.push({ t: 'ball', p: [-Math.cos(wa) * (R2 - j * 0.35), SL * Q.RO + 0.5, -Math.sin(wa) * (R2 - j * 0.35)], r: 0.2 - j * 0.05, col: '#bfe6ff', mat: 'glow', low: true }); }
    for (let i = 0; i < mb; i++) { const b = W.B[i], q = (f * mb + i) * 3, r = Q.BX[q + 2]; if (r > 0) { const x = Q.BX[q], z = Q.BX[q + 1], d = Math.hypot(x - Q.CX[b.side], z); O.push({ t: 'ball', p: [x, SL * d + r + 0.02, z], r, col: Q.teams ? NM[b.col][2] : mode === 'weight' ? (b.heavy ? '#8a8fa3' : '#ffd24a') : NM[b.col][2], mat: 'plain' }); }
      else if (b.out >= 0 && t >= b.out && t < b.out + 0.5) { const k = (t - b.out) / 0.5; O.push({ t: 'ball', p: [Q.CX[b.side] + (b.x - Q.CX[b.side]) * (1 - k), SL * hole - k * 1.5, b.y * (1 - k)], r: b.r * (1 - 0.6 * k), col: NM[b.col][2], mat: 'plain', low: true }); } }
    sparks(O, Q.ev, t, (x, y, z) => [x, SL * Math.hypot(x, y) + 0.3 + z * 0.4, y], 2);
    const c = camT(0, 0, (Q.twin ? 4.9 : Q.RO + 0.5), vert, CO, t, 0.98, 0.05); c.look[1] = 0.6;
    const nm = i => NM[W.B[i].col][T].toUpperCase();
    if (Q.teams) { hud = (T ? 'RED ' : 'КРАСНЫЕ ') + S[st + 1] + ' : ' + S[st + 2] + (T ? ' BLUE' : ' СИНИЕ'); if (done) big = Q.wteam ? (T ? 'BLUE WINS!' : 'ПОБЕДИЛИ СИНИЕ!') : (T ? 'RED WINS!' : 'ПОБЕДИЛИ КРАСНЫЕ!'); }
    else if (Q.twin) { hud = (T ? 'LEFT ' : 'ЛЕВАЯ ') + S[st + 1] + ' : ' + S[st + 2] + (T ? ' RIGHT' : ' ПРАВАЯ'); if (done) big = Q.wteam ? (T ? 'RIGHT WINS!' : 'ПОБЕДИЛА ПРАВАЯ!') : (T ? 'LEFT WINS!' : 'ПОБЕДИЛА ЛЕВАЯ!'); }
    else if (mode === 'weight') { hud = (T ? 'HEAVY ' : 'ТЯЖЁЛЫХ ') + S[st + 1] + (T ? ' · LIGHT ' : ' · ЛЁГКИХ ') + S[st + 2]; if (done) big = Q.wteam ? (T ? 'LIGHT WINS!' : 'ПОБЕДИЛИ ЛЁГКИЕ!') : (T ? 'HEAVY WINS!' : 'ПОБЕДИЛИ ТЯЖЁЛЫЕ!'); }
    else { hud = mode === 'three' && S[st + 5] ? (T ? 'THE FINAL THREE!' : 'ФИНАЛ ТРОИХ!') : mode === 'reverse' ? (S[st + 6] > 0 ? '↻ ' : '↺ ') + (T ? 'LEFT: ' : 'ОСТАЛОСЬ: ') + S[st] : (T ? 'LEFT: ' : 'ОСТАЛОСЬ: ') + S[st]; if (done && Q.win >= 0) big = (T ? 'WINNER: ' : 'ПОБЕДИЛ: ') + nm(Q.win); }
    return { O, eye: c.eye, look: c.look, hud, big, sky: 'night', ground: 'stone' }; } };

// ================================================================ ИГРА 5 · СУМО ШАРОВ
const SU_MODES = ['circle', 'ice', 'shrink', 'duo', 'king', 'giant', 'pillars', 'cup', 'three', 'norim'];
const SU_T = { circle: ['СУМО ШАРОВ: КТО ОСТАНЕТСЯ?', 'BALL SUMO: LAST ONE STANDING'], ice: ['СУМО НА ЛЬДУ', 'SUMO ON ICE'], shrink: ['АРЕНА СЖИМАЕТСЯ', 'THE ARENA IS SHRINKING'], duo: ['ДВА НА ДВА', 'TWO VS TWO'], king: ['ЦАРЬ ГОРЫ', 'KING OF THE HILL'],
  giant: ['ГИГАНТ ПРОТИВ ВСЕХ', 'THE GIANT VS EVERYONE'], pillars: ['СУМО С ПРЕПЯТСТВИЯМИ', 'SUMO WITH OBSTACLES'], cup: ['ТУРНИР: 8 ШАРОВ', 'TOURNAMENT OF 8'], three: ['ТРИ КОМАНДЫ', 'THREE TEAMS'], norim: ['АРЕНА БЕЗ БОРТОВ', 'NO WALLS'] };
G3.sumo = {
  init(Q, seed, o) {
    const R = rnd(seed * 43 + 5), mode = SU_MODES[cl(o.mode | 0, 0, 9)], ev = [], B = [], P = [], R0 = mode === 'norim' ? 2.7 : mode === 'cup' ? 2.4 : 3.3;
    const NB = { circle: 8, ice: 8, shrink: 10, duo: 4, king: 6, giant: 11, pillars: 8, cup: 8, three: 9, norim: 10 }[mode], NT = mode === 'duo' ? 2 : mode === 'three' ? 3 : mode === 'giant' ? 2 : 0, ice = mode === 'ice';
    for (let i = 0; i < NB; i++) { const a = i / NB * TAU + R() * 0.2, d = R0 * 0.62, big = mode === 'giant' && i === 0, r = big ? 0.72 : mode === 'duo' ? 0.42 : mode === 'giant' ? 0.27 : 0.33;
      B.push({ x: big ? 0 : Math.cos(a) * d, y: big ? 0 : Math.sin(a) * d, vx: 0, vy: 0, r, m: r * r * (big ? 0.5 : 1), on: mode === 'cup' ? 0 : 1, col: NT ? (mode === 'giant' ? (big ? 3 : 1) : i % NT) : i, team: NT ? (mode === 'giant' ? (big ? 0 : 1) : i % NT) : i, acc: (big ? 4.5 : 8) + R() * 3, ph: R() * 9, pts: 0, fall: 0, big }); }
    if (mode === 'pillars') for (let i = 0; i < 5; i++) { const a = i / 5 * TAU + 0.3; P.push({ x: Math.cos(a) * 1.55, y: Math.sin(a) * 1.55, r: 0.3, e: 1.25 }); }
    const W = { B, S: [], P, gy: 0, eb: 1.15, ev, hv: 0.8 }; let Ra = R0, hits = 0, win = -1, wteam = -1, left = NB, lastFall = 0; const KK = { ice: 0.45, norim: 0.5, giant: 0.8, duo: 0.8 }[mode] || 1;
    let br = [0, 1, 2, 3, 4, 5, 6, 7], nx2 = [], mi = 0, cur = null, tStart = 0.6, stage = 0;
    W.hv = 0.4; W.hit2 = (a, b, v, t, nx, ny) => { const ma = a.m, mb = b.m, ka = mb / (ma + mb), kb = ma / (ma + mb), kick = KK * (1.0 + v * 0.3); a.vx -= nx * kick * ka * 2; a.vy -= ny * kick * ka * 2; b.vx += nx * kick * kb * 2; b.vy += ny * kick * kb * 2; if (t - (a.lh || -1) > 0.1) { a.lh = t; hits++; ev.push([t, hits, (a.x + b.x) / 2, (a.y + b.y) / 2]); } };
    run(Q, { dur: 64, hz: 240, maxB: NB, ns: 8, W, tail: 3.4,
      pre(t, h) { if (mode === 'shrink') Ra = Math.max(1.1, R0 - Math.max(0, t - 3) * 0.075); if (mode === 'cup') Ra = cur ? Math.max(0.75, R0 - Math.max(0, t - cur.t0 - 3.5) * 0.32) : R0; else if (mode !== 'king' && W.end < 0 && t - lastFall > (mode === 'norim' ? 6 : 9)) Ra = Math.max(mode === 'norim' ? 0.4 : 0.7, Ra - 0.16 * h); const vOut = mode === 'norim' ? 0 : mode === 'cup' ? Math.max(0.5, 2.6 - 0.45 * (t - (cur ? cur.t0 : t))) : mode === 'king' ? 99 : Math.max(0.7, 3.4 - 0.065 * t), ag = 1 + t / 30, ea = mode === 'norim' ? 2.2 : 1.3;
        if (mode === 'cup' && !cur && t >= tStart && W.end < 0) { cur = [br[mi * 2], br[mi * 2 + 1]]; cur.t0 = t; cur.forEach((i, k) => { const b = B[i]; b.on = 1; b.fall = 0; b.x = k ? 1.3 : -1.3; b.y = 0; b.vx = b.vy = 0; }); }
        for (let i = 0; i < NB; i++) { const b = B[i]; if (!b.on) continue; const d = Math.hypot(b.x, b.y) || 1e-6;
          if (b.fall) { if (t - b.fall > 0.9) b.on = 0; continue; }
          if (W.end >= 0) { const k = 1 - 4 * h; b.vx = b.vx * k - b.x * 3 * h; b.vy = b.vy * k - b.y * 3 * h; continue; }
          let tg = null, bd = 1e9; for (let j = 0; j < NB; j++) { const c = B[j]; if (j === i || !c.on || c.fall || c.team === b.team) continue; const dd = Math.hypot(c.x - b.x, c.y - b.y) - (Math.hypot(c.x, c.y) > Ra * 0.7 ? 0.8 : 0); if (dd < bd) { bd = dd; tg = c; } }
          let ax = 0, ay = 0; if (mode === 'king') { ax = -b.x; ay = -b.y; if (tg && bd < 1.2) { ax += (tg.x - b.x) * 1.5; ay += (tg.y - b.y) * 1.5; } } else if (tg) { ax = tg.x - b.x; ay = tg.y - b.y; }
          const al = Math.hypot(ax, ay) || 1; ax /= al; ay /= al; const edge = cl((d - Ra * 0.72) / (Ra * 0.28), 0, 1); ax = ax * (1 - edge * 0.8) - b.x / d * edge * ea; ay = ay * (1 - edge * 0.8) - b.y / d * edge * ea;
          const wob = Math.sin(t * 2.3 + b.ph) * 0.5, acc = b.acc * (ice ? 0.42 : 1) * ag; b.vx += (ax - ay * wob) * acc * h; b.vy += (ay + ax * wob) * acc * h; const k = 1 - (ice ? 0.22 : 1.9) * h; b.vx *= k; b.vy *= k;
          const sp = Math.hypot(b.vx, b.vy); if (sp > 9) { b.vx *= 9 / sp; b.vy *= 9 / sp; }
          if (d > Ra - b.r * 0.3) { const vn = (b.vx * b.x + b.vy * b.y) / d; if (vn < vOut && d < Ra + 0.05) { b.x *= (Ra - b.r * 0.3) / d; b.y *= (Ra - b.r * 0.3) / d; if (vn > 0) { b.vx -= 1.5 * vn * b.x / d; b.vy -= 1.5 * vn * b.y / d; } } else if (d > Ra + b.r * 0.2) { b.fall = t; left--; lastFall = t; ev.push([t, -1, b.x, b.y]); } }
          if (mode === 'king' && d < 0.95) b.pts += 9 * h; } },
      post(t) { if (W.end >= 0) return;
        if (mode === 'king') { for (let i = 0; i < NB; i++) { const b = B[i]; if (b.fall && t - b.fall > 0.85) { b.on = 1; b.fall = 0; const a = R() * TAU; b.x = Math.cos(a) * R0 * 0.8; b.y = Math.sin(a) * R0 * 0.8; b.vx = b.vy = 0; left++; } if (b.pts >= 100) { win = i; W.end = t; } } }
        else if (mode === 'cup') { if (cur) { const a = B[cur[0]], b = B[cur[1]]; let w = -1; if (a.fall && !b.fall) w = cur[1]; else if (b.fall && !a.fall) w = cur[0]; else if (a.fall && b.fall) w = a.fall > b.fall ? cur[0] : cur[1]; else if (t - cur.t0 > 9) { w = Math.hypot(a.x, a.y) < Math.hypot(b.x, b.y) ? cur[0] : cur[1]; const l = B[w === cur[0] ? cur[1] : cur[0]]; l.fall = t; ev.push([t, -1, l.x, l.y]); }
            if (w >= 0 && !cur.w) { cur.w = t; cur.win = w; } if (cur.w && t - cur.w > 1.1) { B[cur[0]].on = B[cur[1]].on = 0; nx2.push(cur.win); mi++; cur = null; tStart = t + 0.3; if (mi * 2 >= br.length) { br = nx2; nx2 = []; mi = 0; stage++; if (br.length === 1) { win = br[0]; W.end = t; B[win].on = 1; B[win].fall = 0; B[win].x = B[win].y = 0; B[win].vx = B[win].vy = 0; } } } } }
        else if (NT) { const tl = new Set(); for (const b of B) if (b.on && !b.fall) tl.add(b.team); if (tl.size <= 1) { wteam = tl.size ? [...tl][0] : 0; W.end = t; } }
        else { const [n, w] = lastAlive(B); if (n <= 1) { win = w; W.end = t; } }
        if (W.end < 0 && t > 59) { W.end = t; let best = 1e9; for (let i = 0; i < NB; i++) { const b = B[i]; if (b.on && !b.fall) { const d = mode === 'king' ? -b.pts : Math.hypot(b.x, b.y); if (d < best) { best = d; win = i; } } } wteam = win >= 0 ? B[win].team : 0; } },
      snap(a, t) { a[0] = left; a[1] = Ra; a[2] = cur ? cur[0] : -1; a[3] = cur ? cur[1] : -1; a[4] = br.length; let bi = 0; for (let i = 0; i < NB; i++) { if (B[i].pts > B[bi].pts) bi = i; } a[5] = bi; a[6] = B[bi].pts; let m = 0; for (let i = 0; i < NB; i++) if (B[i].on && B[i].fall) m |= 1 << i; a[7] = m; } });
    for (const b of B) b.tf = []; Q.mode = mode; Q.R0 = R0; Q.NT = NT; Q.win = win; Q.wteam = wteam; Q.info = () => 'win=' + win + ' team=' + wteam + ' left=' + left; TT(Q, o, SU_T); },
  frame(Q, t, vert, CO, en) {
    const O = [], f = fidx(Q, t), mb = Q.mb, st = f * Q.ns, S = Q.ST, mode = Q.mode, W = Q.W, T = en ? 1 : 0, Ra = S[st + 1], done = Q.end >= 0 && t >= Q.end, ice = mode === 'ice', Y0 = 0.6; let hud = '', big = '';
    O.push({ t: 'ball', p: [0, Y0 - 0.3, 0], r: [Ra + 0.12, 0.3, Ra + 0.12], col: ice ? '#bfe3f5' : '#d9b77a', mat: 'plain' }); O.push({ t: 'ball', p: [0, Y0 - 0.9, 0], r: [Ra * 0.9, 0.6, Ra * 0.9], col: '#2a2c3a', mat: 'plain', low: true });
    if (mode !== 'norim') hring(O, 0, Y0 + 0.03, 0, Ra, 0.16, 0.12, Math.round(18 + Ra * 8), ice ? '#7cc4ea' : '#b5462e'); 
    O.push({ t: 'ball', p: [0, Y0 + 0.005, 0], r: [mode === 'king' ? 0.95 : 0.5, 0.012, mode === 'king' ? 0.95 : 0.5], col: mode === 'king' ? '#ffcc33' : ice ? '#8fd0f0' : '#c59a5a', mat: mode === 'king' ? 'glow' : 'plain', low: true });
    for (const p of W.P) O.push({ t: 'limb', pts: [[p.x, Y0, p.y], [p.x, Y0 + 0.7, p.y]], r0: p.r, r1: p.r * 0.85, col: '#4de0ff', mat: 'plain' });
    const mask = S[st + 7] | 0;
    for (let i = 0; i < mb; i++) { const b = W.B[i], q = (f * mb + i) * 3, r = Q.BX[q + 2]; if (r <= 0) continue; const x = Q.BX[q], z = Q.BX[q + 1], d = Math.hypot(x, z); let y = Y0 + r; if (mask & (1 << i)) { const k = Math.max(0, d - Ra); y -= k * k * 4 + k * 1.2; if (y < -1) continue; }
      O.push({ t: 'ball', p: [x, y, z], r, col: NM[b.col][2], mat: 'plain' }); O.push({ t: 'ball', p: [x, y + r * 0.55, z], r: [r * 0.75, r * 0.5, r * 0.75], col: '#ffffff', mat: 'plain', low: true }); }
    sparks(O, Q.ev, t, (x, y, z) => [x, Y0 + 0.4 + z * 0.5, y], 1);
    const c = camT(0, 0, Q.R0 + 0.8, vert, CO, t, 0.9, 0.06); c.look[1] = Y0;
    const nm = i => NM[W.B[i].col][T].toUpperCase(), TN = mode === 'giant' ? [['ГИГАНТ', 'GIANT'], ['МАЛЫШИ', 'THE SMALL ONES']] : [['КРАСНЫЕ', 'RED'], ['СИНИЕ', 'BLUE'], ['ЗЕЛЁНЫЕ', 'GREEN']];
    if (mode === 'king') { hud = nm(S[st + 5] | 0) + ': ' + Math.min(100, Math.round(S[st + 6])) + ' / 100'; if (done) big = (T ? 'KING: ' : 'ЦАРЬ ГОРЫ: ') + nm(Q.win); }
    else if (mode === 'cup') { const a = S[st + 2], b = S[st + 3], sn = { 8: ['1/4 ФИНАЛА', 'QUARTER-FINAL'], 4: ['ПОЛУФИНАЛ', 'SEMI-FINAL'], 2: ['ФИНАЛ', 'FINAL'] }[S[st + 4] | 0]; if (done) big = (T ? 'CHAMPION: ' : 'ЧЕМПИОН: ') + nm(Q.win); else if (a >= 0 && sn) hud = sn[T] + ': ' + nm(a | 0) + ' — ' + nm(b | 0); }
    else if (Q.NT) { hud = mode === 'giant' ? (T ? 'AGAINST THE GIANT: ' : 'ПРОТИВ ГИГАНТА: ') + Math.max(0, S[st] - 1) : (T ? 'LEFT: ' : 'ОСТАЛОСЬ: ') + S[st]; if (done) big = (T ? 'WINNER: ' : (mode === 'giant' && Q.wteam === 0 ? 'ПОБЕДИЛ: ' : 'ПОБЕДИЛИ: ')) + TN[Q.wteam][T]; }
    else { hud = (T ? 'LEFT: ' : 'ОСТАЛОСЬ: ') + S[st]; if (done && Q.win >= 0) big = (T ? 'WINNER: ' : 'ПОБЕДИЛ: ') + nm(Q.win); }
    return { O, eye: c.eye, look: c.look, hud, big, sky: ice ? 'day' : 'night', ground: 'stone', amb: ice ? [0.8, 0.82, 0.9] : [0.85, 0.85, 0.95] }; } };
// ================================================================ ИГРА 6 · ШАРЫ С ОРУЖИЕМ
const WP_MODES = ['sword', 'hammer', 'shield', 'spear', 'saw', 'boom', 'dual', 'grow', 'random', 'boss'];
const WP_T = { sword: ['БИТВА НА МЕЧАХ', 'SWORD FIGHT'], hammer: ['БИТВА МОЛОТОВ', 'HAMMER FIGHT'], shield: ['МЕЧ И ЩИТ', 'SWORD AND SHIELD'], spear: ['БИТВА НА КОПЬЯХ', 'SPEAR FIGHT'], saw: ['БИТВА ПИЛ', 'SAW FIGHT'], boom: ['БИТВА БУМЕРАНГОВ', 'BOOMERANG FIGHT'],
  dual: ['ДВА КЛИНКА', 'DUAL BLADES'], grow: ['КЛИНОК РАСТЁТ С КАЖДЫМ УДАРОМ', 'THE BLADE GROWS WITH EVERY HIT'], random: ['СЛУЧАЙНОЕ ОРУЖИЕ', 'RANDOM WEAPONS'], boss: ['ТРОЕ ПРОТИВ БОССА', 'THREE VS THE BOSS'] };
const WP_D = { sword: [20, 1.0, 4.2], hammer: [34, 0.75, 2.4], shield: [20, 0.95, 3.6], spear: [22, 1.8, 1.9], saw: [12, 0.45, 5.5], boom: [20, 0, 1.3], dual: [14, 0.85, 3.6], grow: [14, 0.55, 4.2] };      // урон, длина, скорость вращения
// фигуры оружия: [вид, x1, y1, x2, y2]; вид 0 — клинок (отрезок), 1 — круг (x2 = радиус), 2 — щит (отрезок, урона нет)
function wshape(k, x, y, r, a, L, t, ph) { const c = Math.cos(a), s = Math.sin(a), out = [];
  if (k === 'hammer') out.push([1, x + c * (r + L), y + s * (r + L), 0.27, 0]);
  else if (k === 'saw') out.push([1, x + c * (r + L), y + s * (r + L), 0.32, 0]);
  else if (k === 'boom') { const d = r + 0.3 + 2.0 * Math.abs(Math.sin(Math.PI * t / 1.7 + ph)); out.push([1, x + c * d, y + s * d, 0.2, 0]); }
  else { out.push([0, x + c * r, y + s * r, x + c * (r + L), y + s * (r + L)]); if (k === 'dual') out.push([0, x - c * r, y - s * r, x - c * (r + L), y - s * (r + L)]);
    if (k === 'shield') { const mx = x - c * (r + 0.2), my = y - s * (r + 0.2); out.push([2, mx - s * 0.5, my + c * 0.5, mx + s * 0.5, my - c * 0.5]); } }
  return out; }
const dSeg = (px, py, x1, y1, x2, y2) => { const dx = x2 - x1, dy = y2 - y1, u = cl(((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy || 1e-9), 0, 1); return Math.hypot(px - x1 - dx * u, py - y1 - dy * u); };
G3.weapons = {
  init(Q, seed, o) {
    const R = rnd(seed * 47 + 9), mode = WP_MODES[cl(o.mode | 0, 0, 9)], ev = [], B = [], S = [], HX = 2.7, Y0 = 0.8, Y1 = 8.0, boss = mode === 'boss', NB = mode === 'random' || boss ? 4 : 2, pool = ['sword', 'hammer', 'spear', 'saw', 'dual', 'boom'];
    for (const [x1, y1, x2, y2] of [[-HX, Y0, HX, Y0], [-HX, Y1, HX, Y1], [-HX, Y0, -HX, Y1], [HX, Y0, HX, Y1]]) S.push({ a: [x1, y1], b: [x2, y2], th: 0.08, e: 1 });
    for (let i = 0; i < NB; i++) { const big = boss && i === 0, k = mode === 'random' ? pool.splice(Math.floor(R() * pool.length), 1)[0] : boss ? (big ? 'dual' : 'sword') : mode, D = WP_D[k], a = R() * TAU, sp = big ? 2.4 : 3.4 + R() * 0.6, r = big ? 0.62 : 0.36;
      B.push({ x: NB === 2 ? (i ? 1.4 : -1.4) : big ? 0 : [-1.7, 0, 1.7][i - 1 + (boss ? 0 : 1)] || (i - 1.5) * 1.2, y: big ? 5.8 : NB === 2 ? 4.4 : boss ? 2.2 : 2.5 + (i % 2) * 3.5, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp, r, m: r * r, on: 1, col: boss ? (big ? 7 : [0, 1, 2][i - 1]) : i, team: boss ? (big ? 0 : 1) : i, k, dmg: D[0] * (boss && !big ? 1.5 : 1), L: D[1] * (big ? 1.7 : 1), wa: R() * TAU, ww: D[2] * (R() < 0.5 ? -1 : 1) * (big ? 0.7 : 1), hp: big ? 260 : 100, hp0: big ? 260 : 100, sp, cdp: 0, cd: {}, ph: R() * 3, dead: -1 }); }
    if (mode === 'random') [[-1.6, 2.4], [1.6, 2.4], [-1.6, 6.2], [1.6, 6.2]].forEach((q, i) => { B[i].x = q[0]; B[i].y = q[1]; });
    const W = { B, S, P: [], gy: 0, e: 1, eb: 1, ev, hv: 0.5 }; let hits = 0, win = -1, wteam = -1;
    W.hit = (b, k, s2, v, t) => { if (t - (b.lw || -1) > 0.15) { b.lw = t; ev.push([t, -2, b.x, b.y]); } };
    run(Q, { dur: 60, hz: 240, maxB: NB, ns: NB * 3, W, tail: 3.4,
      pre(t, h) { for (const b of B) { if (!b.on) continue; b.wa += b.ww * h; b.cdp -= h; const sp = Math.hypot(b.vx, b.vy) || 1e-6, k = 1 + (b.sp / sp - 1) * Math.min(1, 3 * h); b.vx *= k; b.vy *= k; } },
      post(t, h) { if (W.end >= 0) return; const SH = B.map(b => b.on ? wshape(b.k, b.x, b.y, b.r, b.wa, b.L, t, b.ph) : []);
        for (let i = 0; i < NB; i++) for (let j = i + 1; j < NB; j++) { const a = B[i], b = B[j]; if (!a.on || !b.on || a.team === b.team || a.cdp > 0 || b.cdp > 0) continue; let hit = null;
          for (const p of SH[i]) { if (hit) break; for (const q of SH[j]) { if (p[0] === 1 && q[0] === 1) { if (Math.hypot(p[1] - q[1], p[2] - q[2]) < p[3] + q[3]) hit = [(p[1] + q[1]) / 2, (p[2] + q[2]) / 2]; }
              else if (p[0] === 1 || q[0] === 1) { const c = p[0] === 1 ? p : q, g = p[0] === 1 ? q : p; if (dSeg(c[1], c[2], g[1], g[2], g[3], g[4]) < c[3] + 0.05) hit = [c[1], c[2]]; }
              else for (let u = 0; u <= 1.001; u += 0.2) { const px = p[1] + (p[3] - p[1]) * u, py = p[2] + (p[4] - p[2]) * u; if (dSeg(px, py, q[1], q[2], q[3], q[4]) < 0.09) { hit = [px, py]; break; } } if (hit) break; } }
          if (hit) { a.ww = -a.ww; b.ww = -b.ww; a.cdp = b.cdp = 0.22; ev.push([t, -2, hit[0], hit[1]]); } }
        for (let i = 0; i < NB; i++) { const a = B[i]; if (!a.on) continue; for (let j = 0; j < NB; j++) { const b = B[j]; if (j === i || !b.on || a.team === b.team || (a.cd[j] || 0) > t) continue;
            for (const p of SH[i]) { if (p[0] === 2) continue; const d = p[0] === 1 ? Math.hypot(b.x - p[1], b.y - p[2]) - p[3] : dSeg(b.x, b.y, p[1], p[2], p[3], p[4]) - 0.05; if (d > b.r) continue;
              b.hp = Math.max(0, b.hp - a.dmg); a.cd[j] = t + (a.k === 'saw' ? 0.18 : 0.5); hits++; ev.push([t, hits, b.x, b.y]); const dx = b.x - a.x, dy = b.y - a.y, dd = Math.hypot(dx, dy) || 1, kb = a.k === 'hammer' ? 5 : 2; b.vx += dx / dd * kb; b.vy += dy / dd * kb; if (a.k !== 'saw') a.ww = -a.ww;
              if (mode === 'grow') a.L = Math.min(2.6, a.L + 0.14); if (b.hp <= 0) { b.on = 0; b.dead = t; ev.push([t, -1, b.x, b.y]); } break; } } }
        const tl = new Set(); for (const b of B) if (b.on) tl.add(b.team); if (tl.size <= 1) { wteam = [...tl][0]; win = B.findIndex(b => b.on); W.end = t; }
        if (W.end < 0 && t > 55) { let best = -1; B.forEach((b, i) => { if (b.on && b.hp / b.hp0 > best) { best = b.hp / b.hp0; win = i; } }); wteam = B[win].team; W.end = t; } },
      snap(a) { for (let i = 0; i < NB; i++) { a[i * 3] = B[i].wa; a[i * 3 + 1] = B[i].hp; a[i * 3 + 2] = B[i].L; } } });
    Q.mode = mode; Q.HX = HX; Q.Y0 = Y0; Q.Y1 = Y1; Q.win = win; Q.wteam = wteam; Q.boss = boss; Q.info = () => 'win=' + win + ' hp=' + B.map(b => b.hp).join('/'); TT(Q, o, WP_T); },
  frame(Q, t, vert, CO, en) {
    const O = [], labels = [], f = fidx(Q, t), mb = Q.mb, st = f * Q.ns, S = Q.ST, W = Q.W, T = en ? 1 : 0, done = Q.end >= 0 && t >= Q.end, HX = Q.HX; let hud = '', big = '';
    O.push({ t: 'box', p: [0, (Q.Y0 + Q.Y1) / 2, -0.4], size: [HX * 2 + 0.3, Q.Y1 - Q.Y0 + 0.3, 0.1], col: '#171927', mat: 'plain', shadow: false });
    for (const s of W.S) seg3(O, s.a, s.b, 0.09, 0.6, '#5a5f78', 'plain', 0);
    for (let i = 0; i < mb; i++) { const b = W.B[i], q = (f * mb + i) * 3, r = Q.BX[q + 2], col = NM[b.col][2]; if (r <= 0) continue; const x = Q.BX[q], y = Q.BX[q + 1], wa = S[st + i * 3], hp = S[st + i * 3 + 1], L = S[st + i * 3 + 2], c = Math.cos(wa), s = Math.sin(wa);
      O.push({ t: 'ball', p: [x, y, 0], r, col, mat: 'plain' });
      for (const p of wshape(b.k, x, y, r, wa, L, t, b.ph)) {
        if (p[0] === 0) { seg3(O, [p[1], p[2]], [p[3], p[4]], b.k === 'spear' ? 0.03 : 0.055, 0.1, '#e8ecf5', 'plain', 0.05); if (b.k === 'spear') O.push({ t: 'ball', p: [p[3], p[4], 0.05], r: 0.1, col: '#ffcc33', mat: 'plain', low: true }); else O.push({ t: 'box', p: [p[1], p[2], 0.05], size: [0.08, 0.36, 0.12], rot: [0, 0, Math.atan2(p[4] - p[2], p[3] - p[1])], col: '#8a6a3a', mat: 'plain', shadow: false }); }
        else if (p[0] === 2) seg3(O, [p[1], p[2]], [p[3], p[4]], 0.07, 0.3, '#4de0ff', 'plain', 0.05);
        else if (b.k === 'hammer') { seg3(O, [x + c * r, y + s * r], [p[1], p[2]], 0.04, 0.1, '#8a6a3a', 'plain', 0.05); O.push({ t: 'box', p: [p[1], p[2], 0.05], size: [0.36, 0.56, 0.36], rot: [0, 0, wa], col: '#9aa0b4', mat: 'plain', shadow: false }); }
        else if (b.k === 'saw') { seg3(O, [x + c * r, y + s * r], [p[1], p[2]], 0.03, 0.08, '#8a90a8', 'plain', 0.05); O.push({ t: 'ball', p: [p[1], p[2], 0.05], r: [0.3, 0.3, 0.05], col: '#d8dbe6', mat: 'plain', low: true }); for (let j = 0; j < 8; j++) { const a2 = j / 8 * TAU + t * 14; O.push({ t: 'box', p: [p[1] + Math.cos(a2) * 0.31, p[2] + Math.sin(a2) * 0.31, 0.05], size: [0.1, 0.1, 0.05], rot: [0, 0, a2 + 0.8], col: '#d8dbe6', mat: 'plain', shadow: false }); } }
        else { for (const sg of [-1, 1]) O.push({ t: 'box', p: [p[1], p[2], 0.05], size: [0.34, 0.09, 0.06], rot: [0, 0, t * 12 + sg * 0.6], col: '#ffcc33', mat: 'plain', shadow: false }); } }
      labels.push([[x, y + r + 0.34, 0.2], String(Math.ceil(hp)), '', 1, hp > b.hp0 * 0.5 ? '#7dff9a' : hp > b.hp0 * 0.25 ? '#ffd24a' : '#ff6a5a']); }
    sparks(O, Q.ev, t, (x, y, z) => [x, y, 0.1 + z * 0.3], 1);
    const c = camV(0, (Q.Y0 + Q.Y1) / 2 + 0.3, HX + 0.3, (Q.Y1 - Q.Y0) / 2 + 1.0, vert, CO, t), nm = i => NM[W.B[i].col][T].toUpperCase();
    if (done) big = Q.boss ? (Q.wteam === 0 ? (T ? 'THE BOSS WINS!' : 'ПОБЕДИЛ БОСС!') : (T ? 'THE BOSS IS DOWN!' : 'БОСС ПОВЕРЖЕН!')) : (T ? 'WINNER: ' : 'ПОБЕДИЛ: ') + nm(Q.win);
    else if (mb === 2) hud = nm(0) + ' ' + Math.ceil(S[st + 1]) + ' : ' + Math.ceil(S[st + 4]) + ' ' + nm(1); else if (Q.boss) hud = (T ? 'BOSS: ' : 'БОСС: ') + Math.ceil(S[st + 1]) + ' HP';
    return { O, labels, eye: c.eye, look: c.look, hud, big, sky: 'night', ground: 'stone' }; } };

// ================================================================ ИГРА 8 · БИЛЬЯРД
const BL_MODES = ['eight', 'one', 'round', 'holes', 'giant', 'magnet', 'bomb', 'timed', 'teams', 'hundred'];
const BL_T = { eight: ['КОГДА ЗАБЬЮТ ВОСЬМЁРКУ?', 'WHEN DOES THE 8-BALL DROP?'], one: ['ОДИН УДАР — СКОЛЬКО ШАРОВ?', 'ONE SHOT — HOW MANY BALLS?'], round: ['БИЛЬЯРД НА КРУГЛОМ СТОЛЕ', 'POOL ON A ROUND TABLE'], holes: ['СТОЛ С ДЫРАМИ', 'A TABLE FULL OF HOLES'], giant: ['ГИГАНТСКИЙ СТОЛ', 'THE GIANT TABLE'],
  magnet: ['МАГНИТНЫЕ ШАРЫ', 'MAGNETIC BALLS'], bomb: ['ШАР-БОМБА', 'THE BOMB BALL'], timed: ['30 СЕКУНД: СКОЛЬКО ЗАБЬЮТ?', '30 SECONDS: HOW MANY?'], teams: ['КРАСНЫЕ ПРОТИВ СИНИХ', 'RED VS BLUE'], hundred: ['СТО ШАРОВ НА СТОЛЕ', 'ONE HUNDRED BALLS'] };
G3.pool = {
  init(Q, seed, o) {
    const R = rnd(seed * 53 + 13), mode = BL_MODES[cl(o.mode | 0, 0, 9)], ev = [], B = [], S = [], PK = [], round = mode === 'round', giant = mode === 'giant', HW = giant ? 3.2 : 2.2, HL = giant ? 5.7 : 3.95, RT = 3.1, r = mode === 'hundred' ? 0.1 : 0.14, PR = 0.3;
    if (round) for (let i = 0; i < 8; i++) PK.push([Math.cos(i / 8 * TAU) * RT, Math.sin(i / 8 * TAU) * RT]);
    else { for (const sx of [-1, 1]) for (const sy of [-1, 0, 1]) PK.push([sx * (HW + (sy ? 0.02 : 0.1)), sy * (HL + 0.02)]); const g = 0.36;
      for (const sx of [-1, 1]) { S.push({ a: [sx * HW, -HL + g], b: [sx * HW, -g], th: 0.04, e: 0.8 }, { a: [sx * HW, g], b: [sx * HW, HL - g], th: 0.04, e: 0.8 }); S.push({ a: [-HW + g, sx * HL], b: [HW - g, sx * HL], th: 0.04, e: 0.8 }); } }
    if (mode === 'holes') for (const q of [[-1.15, 0.2], [1.15, -0.2], [0, 2.9]]) PK.push(q);
    B.push({ x: 0, y: round ? -1.9 : -HL * 0.55, vx: 0, vy: 0, r, m: 1, on: 1, cue: 1, col: '#f4f4f4' });
    const rows = giant ? 8 : 5, y0 = round ? 0.4 : HL * 0.3;
    if (mode === 'hundred') for (let i = 0; i < 100; i++) B.push({ x: (R() - 0.5) * (HW * 2 - 0.5), y: -HL * 0.3 + R() * (HL * 1.25), vx: 0, vy: 0, r, m: 1, on: 1, col: hue(R()) });
    else for (let j = 0, n = 0; j < rows; j++) for (let i = 0; i <= j; i++, n++) { const eight = !giant && n === 4 && mode !== 'teams', tm = mode === 'teams' ? n % 2 : -1; B.push({ x: (i - j / 2) * (r * 2 + 0.004), y: y0 + j * (r * 1.74), vx: 0, vy: 0, r, m: 1, on: 1, eight, team: tm, col: tm === 0 ? '#e8382e' : tm === 1 ? '#2f7af0' : eight ? '#15151a' : hue(n * 0.137 % 1) }); }
    if (mode === 'teams') B.pop();
    const NB = B.length, W = { B, S, P: [], gy: 0, e: 0.8, eb: 0.95, ev, hv: 0.3, drag: 0.08 }; let shots = 0, potted = 0, tAim = 0.9, aim = null, hits = 0, turn = 0, boomed = 1, eightAt = -1; const pt = [0, 0], cue = B[0];
    W.hit2 = (a, b, v, t) => { if (t - (a.lh || -1) > 0.05) { a.lh = t; hits++; ev.push([t, hits, (a.x + b.x) / 2, (a.y + b.y) / 2]); }
      if (mode === 'bomb' && !boomed && (a.cue || b.cue)) { boomed = 1; ev.push([t, -1, cue.x, cue.y]); for (const c of B) { if (!c.on || c.cue) continue; const dx = c.x - cue.x, dy = c.y - cue.y, d = Math.hypot(dx, dy) || 1; if (d < 1.9) { c.vx += dx / d * 8 * (1.9 - d) / 1.9; c.vy += dy / d * 8 * (1.9 - d) / 1.9; } } } };
    const dur = mode === 'timed' ? 34 : 48;
    run(Q, { dur, hz: mode === 'hundred' ? 120 : 240, maxB: NB, ns: 8, W, tail: 3.2,
      pre(t, h) { let vmax = 0, left = 0; for (const b of B) { if (!b.on) continue; const sp = Math.hypot(b.vx, b.vy), ns2 = sp - (mode === 'one' ? 0.5 : 1.5) * h; if (ns2 <= 0.02) b.vx = b.vy = 0; else { b.vx *= ns2 / sp; b.vy *= ns2 / sp; vmax = Math.max(vmax, ns2); } if (!b.cue) left++; }
        if (mode === 'magnet') for (let i = 1; i < NB; i++) { const a = B[i]; if (!a.on) continue; for (let j = i + 1; j < NB; j++) { const b = B[j]; if (!b.on) continue; const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy); if (d > 1.3 || d < 0.29) continue; const fk = 0.2 / (d * d) * h; a.vx += dx / d * fk; a.vy += dy / d * fk; b.vx -= dx / d * fk; b.vy -= dy / d * fk; } }
        if (round) for (const b of B) { if (!b.on) continue; const d = Math.hypot(b.x, b.y); if (d > RT - b.r) { const nx = b.x / d, ny = b.y / d, vn = b.vx * nx + b.vy * ny; b.x = nx * (RT - b.r); b.y = ny * (RT - b.r); if (vn > 0) { b.vx -= 1.8 * vn * nx; b.vy -= 1.8 * vn * ny; } } }
        const quick = mode === 'timed' || mode === 'hundred', can = W.end < 0 && left > 0 && (mode !== 'one' || shots === 0) && (mode === 'one' ? t >= tAim : t >= tAim + (shots ? (quick ? 1.0 : 1.5) : 0) && (!cue.on || Math.hypot(cue.vx, cue.vy) < 0.15));
        if (can && !aim) { if (!cue.on) { cue.on = 1; cue.x = 0; cue.y = round ? -1.9 : -HL * 0.55; cue.vx = cue.vy = 0; }
          let best = null, bs = -9; for (let i = 1; i < NB; i++) { const b = B[i]; if (!b.on) continue; if (mode === 'teams' && b.team !== turn) continue; if (mode === 'eight' && (t > 18 ? !b.eight : (b.eight && left > 9))) continue;
            for (const p of PK) { const tx = p[0] - b.x, ty = p[1] - b.y, tl = Math.hypot(tx, ty) || 1, gx = b.x - tx / tl * b.r * 2, gy = b.y - ty / tl * b.r * 2, cx = gx - cue.x, cy = gy - cue.y, cd = Math.hypot(cx, cy) || 1, sc = (cx * tx + cy * ty) / (cd * tl) - cd * 0.03 - tl * 0.04 + R() * 0.12; if (sc > bs) { bs = sc; best = [cx / cd, cy / cd]; } } }
          if (!best) best = [0, 1]; if (shots === 0 && mode !== 'hundred' && mode !== 'teams') best = [(R() - 0.5) * 0.04, 1]; const na = (R() - 0.5) * 0.016; aim = { dx: best[0] - best[1] * na, dy: best[1] + best[0] * na, t: t + (quick ? 0.35 : 0.75) }; }
        if (aim && t >= aim.t) { const pw = mode === 'one' ? 23 : shots === 0 && !quick ? 11 : mode === 'hundred' ? 10 : 6.5 + R() * 2; cue.vx = aim.dx * pw; cue.vy = aim.dy * pw; shots++; boomed = 0; tAim = t + 0.5; ev.push([t, -2, cue.x, cue.y]); aim = null; if (mode === 'teams') turn = 1 - turn; }
        this.aim = aim; this.vmax = vmax; this.left = left; },
      post(t) { for (const b of B) { if (!b.on) continue; for (const p of PK) if (Math.hypot(b.x - p[0], b.y - p[1]) < PR) { b.on = 0; b.pot = t; b.px = p[0]; b.py = p[1]; ev.push([t, -1, p[0], p[1]]); if (!b.cue) { potted++; if (b.team >= 0) pt[b.team]++; if (b.eight) eightAt = t; } break; } }
        if (W.end >= 0) return; const left = B.filter(b => b.on && !b.cue).length;
        if (mode === 'eight' && eightAt >= 0) W.end = t; else if (mode === 'teams' && (pt[0] >= 7 || pt[1] >= 7)) W.end = t; else if (left === 0) W.end = t; else if (mode === 'one' && shots > 0 && this.vmax < 0.06 && t > 3) W.end = t; else if (mode === 'timed' && t >= 31) W.end = t; else if (t > dur - 4) W.end = t; },
      snap(a, t) { a[0] = shots; a[1] = potted; a[2] = this.aim ? 1 : 0; a[3] = this.aim ? this.aim.dx : 0; a[4] = this.aim ? this.aim.dy : 0; a[5] = pt[0]; a[6] = pt[1]; a[7] = this.left; } });
    Q.mode = mode; Q.HW = HW; Q.HL = HL; Q.RT = RT; Q.PK = PK; Q.round = round; Q.fin = [shots, potted, pt[0], pt[1], eightAt]; Q.info = () => 'shots=' + shots + ' potted=' + potted + ' pt=' + pt.join(':') + ' eight=' + eightAt.toFixed(0); TT(Q, o, BL_T); },
  frame(Q, t, vert, CO, en) {
    const O = [], f = fidx(Q, t), mb = Q.mb, st = f * Q.ns, S = Q.ST, W = Q.W, T = en ? 1 : 0, mode = Q.mode, done = Q.end >= 0 && t >= Q.end, HW = Q.HW, HL = Q.HL, Y = 0.5; let hud = '', big = '';
    if (Q.round) { O.push({ t: 'ball', p: [0, Y - 0.12, 0], r: [Q.RT + 0.02, 0.12, Q.RT + 0.02], col: '#1f8a4c', mat: 'plain' }); hring(O, 0, Y + 0.05, 0, Q.RT + 0.16, 0.3, 0.3, 40, '#6a4426'); }
    else { O.push({ t: 'box', p: [0, Y - 0.1, 0], size: [HW * 2 + 0.1, 0.2, HL * 2 + 0.1], col: '#1f8a4c', mat: 'plain', shadow: false }); for (const sx of [-1, 1]) { O.push({ t: 'box', p: [sx * (HW + 0.2), Y + 0.04, 0], size: [0.34, 0.3, HL * 2 + 0.74], col: '#6a4426', mat: 'plain', shadow: false }); O.push({ t: 'box', p: [0, Y + 0.04, sx * (HL + 0.2)], size: [HW * 2 + 0.74, 0.3, 0.34], col: '#6a4426', mat: 'plain', shadow: false }); } }
    for (const p of Q.PK) O.push({ t: 'ball', p: [p[0], Y + 0.19, p[1]], r: [0.27, 0.02, 0.27], col: '#050507', mat: 'plain', low: true });
    for (let i = 0; i < mb; i++) { const b = W.B[i], q = (f * mb + i) * 3, r = Q.BX[q + 2]; if (r > 0) O.push({ t: 'ball', p: [Q.BX[q], Y + r, Q.BX[q + 1]], r, col: b.col, mat: 'plain', low: mb > 40 }); }
    if (S[st + 2]) { const q = f * mb * 3, x = Q.BX[q], z = Q.BX[q + 1], dx = S[st + 3], dy = S[st + 4]; if (Q.BX[q + 2] > 0) { O.push({ t: 'limb', pts: [[x - dx * 0.3, Y + 0.16, z - dy * 0.3], [x - dx * 2.6, Y + 0.3, z - dy * 2.6]], r0: 0.03, r1: 0.055, col: '#e0c890', mat: 'plain' }); for (let j = 1; j <= 6; j++) O.push({ t: 'ball', p: [x + dx * j * 0.35, Y + 0.14, z + dy * j * 0.35], r: 0.03, col: '#ffffff', mat: 'glow', low: true }); } }
    sparks(O, Q.ev, t, (x, y, z) => [x, Y + 0.2 + z * 0.4, y], mb > 40 ? 3 : 1);
    const c = camT(0, 0, (mode === 'giant' ? 3.75 : Q.round ? 3.55 : 2.65), vert, { yaw: CO.yaw + (vert || Q.round ? 0 : Math.PI / 2), zoom: CO.zoom, pitch: CO.pitch }, t, 1.36, 0); c.look[1] = Y;
    const P = T ? 'POTTED: ' : 'ЗАБИТО: ', SH = T ? ' · SHOTS: ' : ' · УДАРОВ: ';
    if (mode === 'teams') { hud = (T ? 'RED ' : 'КРАСНЫЕ ') + S[st + 5] + ' : ' + S[st + 6] + (T ? ' BLUE' : ' СИНИЕ'); if (done) big = Q.fin[2] === Q.fin[3] ? (T ? 'DRAW' : 'НИЧЬЯ') : Q.fin[2] > Q.fin[3] ? (T ? 'RED WINS!' : 'ПОБЕДИЛИ КРАСНЫЕ!') : (T ? 'BLUE WINS!' : 'ПОБЕДИЛИ СИНИЕ!'); }
    else if (mode === 'timed') { hud = (T ? 'TIME: ' : 'ВРЕМЯ: ') + Math.max(0, Math.ceil(31 - t)) + ' · ' + P + S[st + 1]; if (done) big = P + Q.fin[1]; }
    else if (mode === 'eight') { hud = P + S[st + 1] + SH + S[st]; if (done) big = Q.fin[4] >= 0 ? (T ? '8-BALL IN ' : 'ВОСЬМЁРКА ЗА ') + Q.fin[0] + (T ? ' SHOTS' : ' УД.') : P + Q.fin[1]; }
    else { hud = P + S[st + 1] + (mode === 'one' ? '' : SH + S[st]); if (done) big = P + Q.fin[1] + (mode === 'hundred' ? (T ? ' OF 100' : ' ИЗ 100') : ''); }
    return { O, eye: c.eye, look: c.look, hud, big, sky: 'night', ground: 'floor' }; } };
// ================================================================ ИГРА 7 · БОУЛИНГ
const BW_MODES = ['classic', 'giant', 'pits', 'curve', 'ice', 'ramp', 'two', 'tower', 'score', 'flags'];
const BW_T = { classic: ['БУДЕТ ЛИ СТРАЙК?', 'WILL IT BE A STRIKE?'], giant: ['ГИГАНТСКИЕ КЕГЛИ', 'GIANT PINS'], pits: ['ДОРОЖКА С ЯМАМИ', 'A LANE WITH PITS'], curve: ['КРИВАЯ ДОРОЖКА', 'THE CURVED LANE'], ice: ['БОУЛИНГ НА ЛЬДУ', 'BOWLING ON ICE'],
  ramp: ['БОУЛИНГ С ТРАМПЛИНОМ', 'BOWLING WITH A RAMP'], two: ['ДВА ШАРА СРАЗУ', 'TWO BALLS AT ONCE'], tower: ['КЕГЛИ НА БАШНЕ', 'A TOWER OF PINS'], score: ['4 БРОСКА НА СЧЁТ', '4 THROWS FOR POINTS'], flags: ['КАКАЯ СТРАНА УСТОИТ?', 'WHICH COUNTRY STAYS UP?'] };
const CN10 = [['Бразилия', 'Brazil', '#2fbf5a'], ['Япония', 'Japan', '#f4f4f4'], ['Франция', 'France', '#2f7af0'], ['Италия', 'Italy', '#35b558'], ['Канада', 'Canada', '#e8382e'], ['Индия', 'India', '#f5862a'], ['Египет', 'Egypt', '#f2c81e'], ['Мексика', 'Mexico', '#1f8a4c'], ['Турция', 'Turkey', '#d02a2a'], ['Корея', 'Korea', '#9a5cf0']];
const isDown = (b, t) => { for (const q of b.dn) if (t >= q[0] && t < q[1]) return q; return null; };
G3.bowling = {
  init(Q, seed, o) {
    const R = rnd(seed * 59 + 17), mode = BW_MODES[cl(o.mode | 0, 0, 9)], ev = [], B = [], S = [], HW = 1.15, Y0 = -6, YP = 4.2, ice = mode === 'ice', gi = mode === 'giant', pr = gi ? 0.3 : 0.13, PITS = mode === 'pits' ? [[-0.55, -2.0], [0.5, 0.6]] : [];
    const NBALL = mode === 'two' ? 2 : 1; for (let i = 0; i < NBALL; i++) B.push({ x: 0, y: Y0, vx: 0, vy: 0, r: 0.3, m: 2.2, on: 0, ball: 1, dn: [] });
    const rack = []; if (mode === 'tower') { for (let j = 0; j < 3; j++) for (let i = 0; i <= j; i++) rack.push([(i - j / 2) * 0.42, YP + j * 0.36, 0]); for (const q of [[0, YP + 0.36 * 0.9, 1], [-0.21, YP + 0.36 * 1.6, 1], [0.21, YP + 0.36 * 1.6, 1], [0, YP + 0.36 * 1.3, 2]]) rack.push(q); }
    else { const rows = gi ? 3 : 4, dx = gi ? 0.72 : 0.36; for (let j = 0; j < rows; j++) for (let i = 0; i <= j; i++) rack.push([(i - j / 2) * dx, YP + j * dx * 0.87, 0]); }
    rack.forEach((q, i) => B.push({ x: q[0], y: q[1], hx: q[0], hy: q[1], vx: 0, vy: 0, r: pr, m: gi ? 5 : 1, on: 1, tier: q[2], gh: q[2] > 0, fz: q[2] > 0, dn: [], col: mode === 'flags' ? CN10[i][2] : '#f4f4f4' }));
    const NB = B.length, NP = NB - NBALL, pins = B.slice(NBALL);
    if (mode === 'curve') { const pts = []; for (let k = 0; k <= 14; k++) { const y = Y0 + 1 + k * 0.6; pts.push([Math.sin((y - Y0) * 0.75) * 1.0, y]); } for (const sx of [-1, 1]) for (let k = 0; k < 14; k++) S.push({ a: [pts[k][0] + sx * 0.75, pts[k][1]], b: [pts[k + 1][0] + sx * 0.75, pts[k + 1][1]], th: 0.05, e: 0.92 }); Q.curve = pts; }
    for (const sx of [-1, 1]) S.push({ a: [sx * (HW + 0.25), mode === 'curve' ? YP - 0.9 : Y0 - 1, ], b: [sx * (HW + 0.25), YP + 2.4], th: 0.06, e: ice ? 0.95 : 0.5 }); S.push({ a: [-HW - 0.25, YP + 2.4], b: [HW + 0.25, YP + 2.4], th: 0.06, e: ice ? 0.95 : 0.3 });
    if (mode === 'curve') for (const sx of [-1, 1]) S.push({ a: [sx * 0.75 + Q.curve[14][0], Q.curve[14][1]], b: [sx * (HW + 0.25), YP - 0.9], th: 0.05, e: 0.8 });
    const W = { B, S, P: [], gy: 0, e: 0.5, eb: ice ? 0.95 : 0.55, ev, hv: 0.5 }; let thr = 0, tNext = 2.2, tThrow = -1, down = 0, total = 0, hits = 0, first = -1, res = '', frame = 1, lastDown = -1, win = -1;
    const MAXT = { classic: 2, giant: 6, pits: 5, curve: 3, ice: 1, ramp: 3, two: 2, tower: 2, score: 4, flags: 7 }[mode];
    W.hit2 = (a, b, v, t) => { if (t - (a.lh || -1) > 0.04) { a.lh = t; hits++; ev.push([t, hits, (a.x + b.x) / 2, (a.y + b.y) / 2]); } };
    const fell = (b, t) => { if (isDown(b, t)) return; b.dn.push([t, 1e9]); down++; total++; lastDown = B.indexOf(b) - NBALL; b.fa = Math.atan2(b.vy || 1, b.vx || 0.01); };
    run(Q, { dur: 58, hz: 240, maxB: NB, ns: 6, W, tail: 3.4,
      pre(t, h) { if (W.end >= 0) { for (const b of B) { if (b.on) { b.vx *= 1 - 3 * h; b.vy *= 1 - 3 * h; } } return; }
        let busy = 0; for (const b of B) { if (!b.on || b.fz) continue; const sp = Math.hypot(b.vx, b.vy), fr = b.ball ? (ice ? 0 : 0.25) : (ice ? 0.05 : isDown(b, t) ? 3.2 : 9), ns2 = sp - fr * h; if (ns2 <= 0.02) b.vx = b.vy = 0; else { b.vx *= ns2 / sp; b.vy *= ns2 / sp; if (ns2 > 0.25) busy = 1; }
          if (b.ball) { b.gh = mode === 'ramp' && b.y > -2.6 && b.y < -0.5; for (const q of PITS) if (Math.hypot(b.x - q[0], b.y - q[1]) < 0.32) { b.on = 0; ev.push([t, -1, b.x, b.y]); } if (b.y > YP + 2.0 || (sp < 0.3 && t - tThrow > 1.2)) b.on = 0; if (mode !== 'curve' && Math.abs(b.x) > HW + 0.05 && b.y < YP - 0.6) b.on = 0; }
          else if (!isDown(b, t) && Math.hypot(b.x - b.hx, b.y - b.hy) > (gi ? 0.2 : 0.12)) fell(b, t); }
        if (mode === 'tower') for (const b of pins) { if (!b.tier || isDown(b, t)) continue; let sup = 0; for (const c of pins) if (c.tier === b.tier - 1 && !isDown(c, t) && Math.hypot(c.hx - b.hx, c.hy - b.hy) < 0.34) sup++; if (sup < 2) { b.fz = 0; b.gh = 0; b.vx = (R() - 0.5) * 1.5; b.vy = 1 + R(); fell(b, t); } }
        const balls = B.slice(0, NBALL), flying = balls.some(b => b.on);
        if (!flying && tThrow >= 0 && !this.done && (!busy || t - tThrow > (ice ? 13 : 6))) { this.done = 1; if (thr === 1) first = down;
          const standing = pins.filter(b => !isDown(b, t)).length;
          if (mode === 'flags' ? standing <= 1 : (thr >= MAXT || (standing === 0 && mode !== 'score'))) { W.end = t; win = mode === 'flags' ? (standing ? pins.findIndex(b => !isDown(b, t)) : lastDown) : -1; res = mode === 'classic' ? (first === NP ? 'strike' : standing === 0 ? 'spare' : '') : ''; return; }
          tNext = t + 1.6; if (mode === 'score') { for (const b of pins) { const q = isDown(b, t); if (q) q[1] = t + 0.8; b.x = b.hx; b.y = b.hy; b.vx = b.vy = 0; } down = 0; frame++; } }
        if (!flying && t >= tNext && (tThrow < 0 || this.done) && thr < MAXT && W.end < 0) { this.done = 0; thr++; tThrow = t; const tg = pins.filter(b => !isDown(b, t)), aim = tg.length ? tg[Math.floor(R() * tg.length)] : pins[0];
          balls.forEach((b, i) => { b.on = 1; b.x = NBALL === 2 ? (i ? 0.6 : -0.6) : mode === 'curve' ? Q.curve[0][0] : (R() - 0.5) * 0.8; b.y = Y0; const ax = (thr === 1 && mode !== 'flags' && mode !== 'giant' ? (R() - 0.5) * 1.3 : aim.hx + (R() - 0.5) * 0.4), dx = ax - b.x, dy = YP - Y0, dl = Math.hypot(dx, dy), sp = mode === 'curve' ? 6 : 7.5; b.vx = mode === 'curve' ? 2.5 : dx / dl * sp; b.vy = dy / dl * sp; }); ev.push([t, -2, 0, Y0]); }
        this.thr = thr; this.down = down; this.frame = frame; this.total = total; },
      post(t) { if (W.end < 0 && t > 54) W.end = t; },
      snap(a) { a[0] = this.thr || 0; a[1] = this.down || 0; a[2] = this.frame || 1; a[3] = this.total || 0; } });
    Q.mode = mode; Q.HW = HW; Q.Y0 = Y0; Q.YP = YP; Q.NBALL = NBALL; Q.NP = NP; Q.PITS = PITS; Q.res = res; Q.win = win; Q.fin = [thr, down, total]; Q.gi = gi; Q.info = () => 'thr=' + thr + ' down=' + down + ' total=' + total + ' res=' + res + ' win=' + win; TT(Q, o, BW_T); },
  frame(Q, t, vert, CO, en) {
    const O = [], labels = [], f = fidx(Q, t), mb = Q.mb, st = f * Q.ns, S = Q.ST, W = Q.W, T = en ? 1 : 0, mode = Q.mode, done = Q.end >= 0 && t >= Q.end, HW = Q.HW, Y = 0.4, ice = mode === 'ice', L0 = Q.Y0 - 1, L1 = Q.YP + 2.4; let hud = '', big = '';
    O.push({ t: 'box', p: [0, Y - 0.1, (L0 + L1) / 2], size: [HW * 2 + 0.5, 0.2, L1 - L0], col: ice ? '#cfeaf7' : '#d9b77a', mat: 'plain', shadow: false });
    for (const s of W.S) { const a = s.a, b = s.b, Lg = Math.hypot(b[0] - a[0], b[1] - a[1]); O.push({ t: 'box', p: [(a[0] + b[0]) / 2, Y + 0.12, (a[1] + b[1]) / 2], size: [0.1, 0.24, Lg + 0.08], rot: [Math.atan2(b[0] - a[0], b[1] - a[1]), 0, 0], col: '#5a4a3a', mat: 'plain', shadow: false }); }
    for (const q of Q.PITS) O.push({ t: 'ball', p: [q[0], Y + 0.01, q[1]], r: [0.34, 0.015, 0.34], col: '#050507', mat: 'plain', low: true });
    if (mode === 'ramp') { O.push({ t: 'box', p: [0, Y + 0.12, -2.9], size: [HW * 2, 0.24, 0.7], rot: [0, 0.32, 0], col: '#ffcc33', mat: 'plain', shadow: false }); for (let i = 0; i < 5; i++) O.push({ t: 'box', p: [-0.9 + i * 0.45, Y + 0.2, -1.5], size: [0.36, 0.4, 0.36], col: '#e8382e', mat: 'plain', shadow: false }); }
    for (let i = 0; i < mb; i++) { const b = W.B[i], q = (f * mb + i) * 3, r = Q.BX[q + 2]; if (r <= 0) continue; const x = Q.BX[q], z = Q.BX[q + 1];
      if (b.ball) { let h2 = 0; if (mode === 'ramp' && z > -2.9 && z < -0.3) { const u = (z + 2.9) / 2.6; h2 = 4 * u * (1 - u) * 1.0; } O.push({ t: 'ball', p: [x, Y + r + h2, z], r, col: i ? '#2f7af0' : '#c0392b', mat: 'plain' }); continue; }
      const d = isDown(b, t), k = d ? sm((t - d[0]) / 0.3) : 0, hgt = r * (Q.gi ? 4.2 : 5.2), yb = Y + (d ? 0 : b.tier * hgt * 1.02) + (d && b.tier ? Math.max(0, b.tier * hgt * (1 - (t - d[0]) * 3)) : 0), fa = b.fa || 0, tx = Math.cos(fa) * Math.sin(k * 1.45) * hgt, tz = Math.sin(fa) * Math.sin(k * 1.45) * hgt, ty = Math.cos(k * 1.45) * hgt + (d ? r * 0.8 * k : 0);
      O.push({ t: 'limb', pts: [[x, yb + (d ? r * 0.7 * k : 0), z], [x + tx * 0.55, yb + ty * 0.55, z + tz * 0.55], [x + tx, yb + ty, z + tz]], r0: r * 0.95, r1: r * 0.5, col: b.col, mat: 'plain' }); O.push({ t: 'ball', p: [x + tx, yb + ty, z + tz], r: r * 0.62, col: mode === 'flags' ? b.col : '#f4f4f4', mat: 'plain', low: true }); O.push({ t: 'ball', p: [x + tx * 0.72, yb + ty * 0.72, z + tz * 0.72], r: r * 0.6, col: '#e8382e', mat: 'plain', low: true });
      if (mode === 'flags' && !d && Q.NP - S[st + 1] <= 4) labels.push([[x, Y + hgt + 0.25 + ((i - Q.NBALL) % 2) * 0.22, z], CN10[i - Q.NBALL][T], '', 1, b.col]); }
    sparks(O, Q.ev, t, (x, y, z) => [x, Y + 0.3 + z * 0.4, y], 1);
    const c = camT(0, (L0 + L1) / 2 + (vert ? 0.6 : 0), (vert ? 3.75 : 4.3), vert, { yaw: CO.yaw + (vert ? 0 : Math.PI / 2), zoom: CO.zoom, pitch: CO.pitch }, t, 1.12, 0); c.look[1] = Y;
    const D = T ? 'DOWN: ' : 'СБИТО: ';
    if (mode === 'score') { hud = (T ? 'THROW ' : 'БРОСОК ') + Math.min(4, S[st + 2]) + '/4 · ' + (T ? 'SCORE: ' : 'СЧЁТ: ') + S[st + 3]; if (done) big = (T ? 'TOTAL: ' : 'ИТОГО: ') + Q.fin[2] + (T ? ' OF 40' : ' ИЗ 40'); }
    else if (mode === 'flags') { hud = (T ? 'STANDING: ' : 'СТОЯТ: ') + (Q.NP - S[st + 1]); if (done && Q.win >= 0) big = (T ? 'WINNER: ' : 'УСТОЯЛА: ') + CN10[Q.win][T].toUpperCase(); }
    else { hud = D + S[st + 1] + ' / ' + Q.NP + (S[st] > 0 ? (T ? ' · THROW ' : ' · БРОСОК ') + S[st] : ''); if (done) big = Q.res === 'strike' ? (T ? 'STRIKE!' : 'СТРАЙК!') : Q.res === 'spare' ? (T ? 'SPARE!' : 'СПЭР!') : D + Q.fin[1] + (T ? ' OF ' : ' ИЗ ') + Q.NP; }
    return { O, labels, eye: c.eye, look: c.look, hud, big, sky: 'night', ground: 'floor' }; } };

// ================================================================ ИГРА 9 · МАЯТНИК-РАЗРУШИТЕЛЬ
const PD_MODES = ['wall', 'tower', 'glass', 'barrels', 'castle', 'sky', 'two', 'grow', 'domino', 'bridge'];
const PD_T = { wall: ['МАЯТНИК ПРОТИВ СТЕНЫ', 'WRECKING BALL VS WALL'], tower: ['МАЯТНИК ПРОТИВ БАШНИ', 'WRECKING BALL VS TOWER'], glass: ['МАЯТНИК ПРОТИВ СТЕКЛА', 'WRECKING BALL VS GLASS'], barrels: ['МАЯТНИК ПРОТИВ БОЧЕК', 'WRECKING BALL VS BARRELS'], castle: ['МАЯТНИК ПРОТИВ ЗАМКА', 'WRECKING BALL VS CASTLE'],
  sky: ['МАЯТНИК ПРОТИВ НЕБОСКРЁБА', 'WRECKING BALL VS SKYSCRAPER'], two: ['ДВА МАЯТНИКА', 'TWO WRECKING BALLS'], grow: ['ШАР РАСТЁТ С КАЖДЫМ ВЗМАХОМ', 'THE BALL GROWS WITH EVERY SWING'], domino: ['МАЯТНИК И ГИГАНТСКОЕ ДОМИНО', 'WRECKING BALL AND GIANT DOMINOES'], bridge: ['МАЯТНИК ПРОТИВ МОСТА', 'WRECKING BALL VS BRIDGE'] };
G3.pendulum = {
  init(Q, seed, o) {
    const R = rnd(seed * 61 + 19), mode = PD_MODES[cl(o.mode | 0, 0, 9)], ev = [], B = [], S = [{ a: [-30, 0], b: [30, 0], th: 0.05, e: 0.15 }], s = mode === 'glass' ? 0.22 : mode === 'barrels' ? 0.56 : 0.36, two = mode === 'two', NP = two ? 2 : 1, DOM = [];
    const tall = mode === 'sky' ? 11.5 : mode === 'tower' ? 8.5 : 6.0, PV = [], bobR = mode === 'grow' ? 0.34 : mode === 'sky' ? 0.7 : 0.55;
    for (let i = 0; i < NP; i++) { const L = mode === 'bridge' ? 4.6 : tall * 0.78, px = two ? (i ? 4.4 : -1.6) : mode === 'bridge' ? 1.6 : -0.3, py = mode === 'bridge' ? 3.11 + L + 0.3 : L + bobR + 0.5; const fix = mode === 'bridge' || mode === 'domino'; PV.push({ px, py, L: fix ? L : L - Math.min(1.9, tall * 0.3), LM: L, th: (i ? 1 : -1) * (mode === 'bridge' ? 1.35 : 1.25), w: 0, t0: 1.2 + i * 2.2 }); B.push({ x: 0, y: 0, vx: 0, vy: 0, r: bobR, m: 50, on: 1, fz: 1, bob: 1 }); }
    const blk = (x, y, k) => { const b = Object.assign({ x, y, hx: x, hy: y, vx: 0, vy: 0, r: s * 0.52, m: 1, on: 1, fz: 1, slp: 1, ang: 0, wv: 0, col: '#c96a3c', sup: null, i: B.length }, k || {}); B.push(b); return b; };
    const grid = (x0, nx, ny, col, y0) => { const G = []; for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) { const b = blk(x0 + (i + 0.5) * s, (y0 || 0) + (j + 0.5) * s + 0.05, { col: typeof col === 'function' ? col(i, j) : col }); b.sup = j ? [G[(j - 1) * nx + i]] : (y0 ? [] : null); G.push(b); } return G; };
    const brick = (i, j) => (i + j) % 2 ? '#c96a3c' : '#b4552e';
    if (mode === 'wall' || two) grid(two ? 0.4 : 1.3, 7, 13, brick); else if (mode === 'tower') grid(1.7, 3, 21, (i, j) => j % 4 === 3 ? '#8a90a8' : '#d8dbe6'); else if (mode === 'sky') grid(1.5, 5, 30, (i, j) => (i + j) % 3 ? '#3f6fb8' : '#9fd0ff');
    else if (mode === 'glass') for (let k = 0; k < 5; k++) grid(1.0 + k * 0.75, 1, 20, '#9fe8ff'); else if (mode === 'grow') grid(1.4, 8, 12, brick);
    else if (mode === 'castle') { grid(1.2, 3, 12, '#9aa0b4'); grid(1.2 + 3 * s, 7, 6, (i, j) => (i + j) % 2 ? '#8a90a8' : '#7a8098'); grid(1.2 + 10 * s, 3, 12, '#9aa0b4'); }
    else if (mode === 'barrels') { for (let j = 0; j < 6; j++) for (let i = 0; i < 7 - j; i++) { const b = blk(1.3 + (i + 0.5 + j / 2) * s, (j * 0.87 + 0.5) * s + 0.05, { col: (i * 3 + j * 5) % 7 === 0 ? '#e8382e' : '#3f7fd0', tnt: (i * 3 + j * 5) % 7 === 0, brl: 1 }); b.sup = j ? B.filter(c => c.brl && Math.abs(c.hy - (b.hy - 0.87 * s)) < 0.05 && Math.abs(c.hx - b.hx) < s * 0.6) : null; } }
    else if (mode === 'bridge') { grid(-1.0, 2, 9, '#8a90a8'); grid(3.5, 2, 9, '#8a90a8'); const dk = []; for (let i = 0; i < 11; i++) dk.push(blk(-1.0 + 2 * s + (i + 0.5) * (3.5 + 1.0 - 2 * s) / 11, 9 * s + 0.05 - s / 2, { col: i % 2 ? '#a0683c' : '#8a5a34', dk: 1 })); dk.forEach((b, i) => { b.sup = [dk[i - 1] || B[NP + 17], dk[i + 1] || B[NP + 18 + 16]]; b.any = 1; }); }
    else if (mode === 'domino') for (let i = 0; i < 18; i++) DOM.push({ x: 1.3 + i * 0.85, h: 2.4, t: -1 });
    const NB = B.length, NK = NB - NP, W = { B, S, P: [], e: 0.15, eb: 0.2, mu: 6, ev, hv: 0.6 }; let hits = 0, awake = 0, lastWake = 0, swings = 0, fallen = 0;
    const wake = (b, t, vx, vy) => { if (!b.slp) return; b.slp = 0; b.fz = 0; b.tw = t; b.vx = vx; b.vy = vy; b.wv = (R() - 0.5) * 8; awake++; lastWake = t; if (t - (wake.l || -1) > 0.05) { wake.l = t; hits++; ev.push([t, hits, b.x, b.y]); } if (b.tnt) b.boom = t + 0.25; };
    W.hit2 = (a, b, v, t) => { if (a.slp && !b.slp && v > (b.bob ? 0.3 : 1.6)) wake(a, t, b.vx * 0.75, b.vy * 0.75); else if (b.slp && !a.slp && v > (a.bob ? 0.3 : 1.6)) wake(b, t, a.vx * 0.75, a.vy * 0.75); if (a.bob || b.bob) { const p = PV[B.indexOf(a.bob ? a : b)]; p.w *= 0.9985; } };
    run(Q, { dur: mode === 'domino' ? 26 : 34, hz: 240, maxB: NB, ns: 6 + NP * 3, W, tail: 3.2,
      pre(t, h) { PV.forEach((p, i) => { const b = B[i]; if (t >= p.t0 + 1.0) { p.w += -(9.8 / p.L) * Math.sin(p.th) * h; p.w *= 1 - 0.03 * h; const o2 = p.th; p.th += p.w * h; if (o2 * p.th < 0) { swings++; p.L = Math.min(p.LM, p.L + 0.24); if (mode === 'grow') b.r = Math.min(1.25, b.r + 0.13); } } const nx = p.px + Math.sin(p.th) * p.L, ny = p.py - Math.cos(p.th) * p.L; b.vx = (nx - b.x) / h; b.vy = (ny - b.y) / h; if (t === 0) b.vx = b.vy = 0; b.x = nx; b.y = ny; b.ox = nx; b.oy = ny;
          for (const d of DOM) if (d.t < 0 && Math.abs(nx - d.x) < b.r + 0.1 && ny < d.h + b.r) { if (d === DOM[0]) { DOM.forEach((q, k) => { q.t = t + k * 0.3; }); p.w *= -0.35; ev.push([t, -1, d.x, 1.5]); } } });
        if (DOM.length) { let n = 0; DOM.forEach((d, k) => { if (d.t >= 0 && t >= d.t + 0.3) n++; if (d.t >= 0 && !d.s && t >= d.t) { d.s = 1; ev.push([t, k + 1, d.x, 1.2]); } }); fallen = n; if (n >= DOM.length && W.end < 0) W.end = t; return; }
        for (let i = NP; i < NB; i++) { const b = B[i]; if (b.slp) { if (b.sup && (b.any ? b.sup.some(c => !c.slp) : b.sup.length && b.sup.every(c => !c.slp)) && !b.pend) b.pend = t + 0.2; if (b.pend && t >= b.pend) wake(b, t, (R() - 0.5) * 0.6, 0); continue; }
          b.ang += b.wv * h; b.wv *= 1 - 1.2 * h; if (b.y < b.r + 0.12) { b.wv = -b.vx / b.r * 0.5; const k = 1 - 2.5 * h; b.vx *= k; }
          if (b.boom && t >= b.boom) { b.boom = 0; b.on = 0; b.gone = t; ev.push([t, -1, b.x, b.y]); for (let j = NP; j < NB; j++) { const c = B[j]; if (c === b || !c.on) continue; const dx = c.x - b.x, dy = c.y - b.y, d = Math.hypot(dx, dy) || 1; if (d < 1.7) { if (c.slp) wake(c, t, 0, 0); c.vx += dx / d * 9 * (1.7 - d) / 1.7; c.vy += dy / d * 9 * (1.7 - d) / 1.7 + 2; } } } } },
      post(t) { for (let i = 0; i < NP; i++) { B[i].x = B[i].ox; B[i].y = B[i].oy; } if (W.end < 0 && !DOM.length && ((awake >= NK && t - lastWake > 4) || (t > 14 && t - lastWake > 7) || t > 30)) W.end = t; if (W.end < 0 && DOM.length && t > 22) W.end = t; },
      snap(a) { a[0] = awake; a[1] = swings; a[2] = fallen; for (let i = 0; i < NP; i++) { a[6 + i * 3] = PV[i].th; a[7 + i * 3] = B[i].r; a[8 + i * 3] = PV[i].L; } } });
    Q.mode = mode; Q.PV = PV; Q.NP = NP; Q.NK = NK; Q.s = s; Q.DOM = DOM; Q.tall = tall; Q.fin = awake; Q.info = () => 'awake=' + awake + '/' + NK + ' swings=' + swings + ' fallen=' + fallen; TT(Q, o, PD_T); },
  frame(Q, t, vert, CO, en) {
    const O = [], sh = [], f = fidx(Q, t), mb = Q.mb, st = f * Q.ns, S = Q.ST, W = Q.W, T = en ? 1 : 0, mode = Q.mode, done = Q.end >= 0 && t >= Q.end, s = Q.s; let hud = '', big = '';
    Q.PV.forEach((p, i) => { const th = S[st + 6 + i * 3], r = S[st + 7 + i * 3] || W.B[i].r, LL = S[st + 8 + i * 3] || p.L, x = p.px + Math.sin(th) * LL, y = p.py - Math.cos(th) * LL; O.push({ t: 'limb', pts: [[p.px, p.py, 0], [x, y, 0]], r0: 0.035, r1: 0.035, col: '#8a90a8', mat: 'plain' }); O.push({ t: 'ball', p: [x, y, 0], r, col: '#2a2c3a', mat: 'plain' }); O.push({ t: 'ball', p: [x, y, 0], r: [r * 1.02, r * 0.16, r * 1.02], col: '#ffcc33', mat: 'plain', low: true });
      O.push({ t: 'box', p: [p.px, p.py + 0.1, 0], size: [0.5, 0.2, 0.5], col: '#5a5f78', mat: 'plain', shadow: false }); O.push({ t: 'limb', pts: [[p.px - (i ? -1 : 1) * 1.6, 0, -0.9], [p.px, p.py + 0.1, -0.2]], r0: 0.12, r1: 0.08, col: '#f2c81e', mat: 'plain' }); });
    for (let i = Q.NP; i < mb; i++) { const b = W.B[i], q = (f * mb + i) * 3, r = Q.BX[q + 2]; if (r <= 0) continue; const x = Q.BX[q], y = Q.BX[q + 1], aw = b.tw !== undefined && t >= b.tw, ang = aw ? (t - b.tw) * (b.wv0 || 3) * (i % 2 ? 1 : -1) * Math.min(1, Math.hypot(x - b.hx, y - b.hy) * 2) : 0;
      if (b.brl) O.push({ t: 'limb', pts: [[x, y, -0.34], [x, y, 0.34]], r0: r * 1.02, r1: r * 1.02, col: b.col, mat: 'plain' }); else O.push({ t: 'box', p: [x, y, 0], size: [s * (b.dk ? 1.12 : 0.97), s * (b.dk ? 0.5 : 0.97), mode === 'glass' ? 0.9 : 0.7], rot: [0, 0, ang], col: b.col, mat: 'plain', shadow: false }); }
    for (const d of Q.DOM) { const k = d.t >= 0 ? sm((t - d.t) / 0.34) : 0, a = k * 1.3, w = 0.22, cx = d.x + w / 2 + Math.sin(a) * d.h / 2 - Math.cos(a) * w / 2, cy = Math.cos(a) * d.h / 2 + Math.sin(a) * w / 2; O.push({ t: 'box', p: [cx, cy + 0.03, 0], size: [w, d.h, 1.3], rot: [0, 0, -a], col: hue((d.x * 0.08) % 1), mat: 'plain', shadow: false }); }
    if (mode === 'bridge') O.push({ t: 'box', p: [1.6, 0.06, 0], size: [3.6, 0.1, 3], col: '#1d6fd8', mat: 'plain', shadow: false });
    sparks(O, Q.ev, t, (x, y, z) => [x, y, 0.3 + z * 0.3], 2);
    let DX = 1.0; for (const d of Q.DOM) if (d.t >= 0 && t >= d.t) DX = d.x + 0.85 * sm((t - d.t) / 0.3) - 0.4; const tall = Q.tall, wide = mode === 'domino' ? 3.4 : mode === 'castle' || mode === 'two' ? 4.4 : 4.0, cx = mode === 'domino' ? DX : mode === 'two' ? 1.5 : mode === 'bridge' ? 1.6 : 1.7, top = Math.max(tall, Q.PV[0].py + 0.4), c = camV(cx, top / 2 + 0.2, wide, top / 2 + 1.1, vert, CO, t);
    const pc = Math.round(S[st] / Math.max(1, Q.NK) * 100);
    if (mode === 'domino') { hud = (T ? 'FALLEN: ' : 'УПАЛО: ') + S[st + 2] + ' / ' + Q.DOM.length; if (done) big = S[st + 2] >= Q.DOM.length ? (T ? 'ALL DOWN!' : 'ВСЕ УПАЛИ!') : (T ? 'FALLEN: ' : 'УПАЛО: ') + S[st + 2]; }
    else { hud = (T ? 'DESTROYED: ' : 'РАЗРУШЕНО: ') + pc + '%'; if (done) big = pc >= 100 ? (T ? 'TOTAL DESTRUCTION!' : 'РАЗРУШЕНО ПОЛНОСТЬЮ!') : (T ? 'DESTROYED: ' : 'РАЗРУШЕНО: ') + Math.round(Q.fin / Math.max(1, Q.NK) * 100) + '%'; }
    return { O, sh, eye: c.eye, look: c.look, hud, big, sky: 'day', ground: 'dirt', amb: [0.78, 0.8, 0.86] }; } };
// ================================================================ ИГРА 10 · МАГНИТЫ
const MG_MODES = ['pull', 'push', 'coins', 'race', 'flip', 'maze', 'giant', 'duo', 'trap', 'dust'];
const MG_T = { pull: ['МАГНИТ ПРИТЯГИВАЕТ ВСЁ', 'THE MAGNET PULLS EVERYTHING'], push: ['МАГНИТ ВСЕХ ОТТАЛКИВАЕТ', 'THE MAGNET PUSHES EVERYONE'], coins: ['МАГНИТ СОБИРАЕТ МОНЕТЫ', 'THE MAGNET COLLECTS COINS'], race: ['КРАСНЫЙ ИЛИ СИНИЙ МАГНИТ?', 'RED OR BLUE MAGNET?'], flip: ['СМЕНА ПОЛЮСОВ', 'POLARITY FLIP'],
  maze: ['МАГНИТ ВЕДЁТ ШАР ЧЕРЕЗ ЛАБИРИНТ', 'A MAGNET GUIDES THE BALL'], giant: ['ГИГАНТСКИЙ МАГНИТ', 'THE GIANT MAGNET'], duo: ['ДВА МАГНИТА ТЯНУТ ШАРЫ', 'TWO MAGNETS, ONE TUG OF WAR'], trap: ['КТО НЕ ПОПАДЁТ В ЛОВУШКУ?', 'WHO AVOIDS THE TRAP?'], dust: ['ЖЕЛЕЗНАЯ ПЫЛЬ', 'IRON FILINGS'] };
G3.magnets = {
  init(Q, seed, o) {
    const R = rnd(seed * 67 + 23), mode = MG_MODES[cl(o.mode | 0, 0, 9)], ev = [], B = [], S = [], RT = 3.6, M = [{ x: 0, y: 0, col: 0 }, { x: 0, y: 0, col: 1 }], two = mode === 'race' || mode === 'duo';
    const NB = { pull: 60, push: 50, coins: 40, race: 40, flip: 45, maze: 1, giant: 46, duo: 7, trap: 10, dust: 1 }[mode];
    for (let i = 0; i < NB; i++) { const a = R() * TAU, d = mode === 'duo' ? R() * 0.5 : mode === 'trap' ? 2.2 + R() : (0.9 + R() * 2.5) * (mode === 'push' ? 0.85 : 1), big = mode === 'giant' ? (i % 9 === 0 ? 0.36 : i % 4 === 0 ? 0.22 : 0.12) : 0, r = big || (mode === 'coins' ? 0.14 : mode === 'trap' ? 0.24 : mode === 'duo' ? 0.2 : 0.13), sp = mode === 'trap' ? 3.2 : 0;
      B.push({ x: Math.cos(a) * d, y: Math.sin(a) * d, vx: Math.cos(a * 3) * sp, vy: Math.sin(a * 3) * sp, r, m: r * r, on: 1, col: mode === 'trap' ? NM[i][2] : mode === 'coins' ? '#ffcc33' : '#b9bfd0', st: -1, own: -1, gh: mode === 'coins' }); }
    const MZ = []; if (mode === 'maze') { const w = 2.6, dy = 1.1, yc = k => -3.3 + (k + 0.5) * dy; MZ.push([-w + 0.45, yc(0)]);
      for (let j = 1; j <= 5; j++) { const sd = j % 2 ? 1 : -1; S.push({ a: [sd > 0 ? -w : -w + 0.9, -3.3 + j * dy], b: [sd > 0 ? w - 0.9 : w, -3.3 + j * dy], th: 0.06, e: 0.3 }); MZ.push([sd * (w - 0.45), yc(j - 1)], [sd * (w - 0.45), yc(j)]); }
      MZ.push([w - 0.45, yc(5)], [w - 0.45, 3.9]); S.push({ a: [-w, -3.3], b: [-w, 3.3], th: 0.06 }, { a: [w, -3.3], b: [w, 3.3], th: 0.06 }, { a: [-w, -3.3], b: [w, -3.3], th: 0.06 }, { a: [-w, 3.3], b: [w - 0.9, 3.3], th: 0.06 }); if (seed % 2) { for (const q of S) { q.a[0] = -q.a[0]; q.b[0] = -q.b[0]; } for (const q of MZ) q[0] = -q[0]; } B[0].x = MZ[0][0]; B[0].y = MZ[0][1]; B[0].r = 0.2; B[0].col = '#ffd24a'; }
    const W = { B, S, P: [], gy: 0, e: 0.5, eb: 0.4, ev, hv: 0.6, bb: mode !== 'coins' }; let cnt = 0, c2 = 0, hits = 0, pol = 1, win = -1, left = NB, wp = 0, Rg = 0.6; const cnts = [0, 0];
    W.hit2 = (a, b, v, t) => { if (v > 1.2 && t - (a.lh || -1) > 0.08) { a.lh = t; hits++; ev.push([t, hits, (a.x + b.x) / 2, (a.y + b.y) / 2]); } };
    const dur = { pull: 24, push: 30, coins: 30, race: 28, flip: 24, maze: 40, giant: 30, duo: 30, trap: 46, dust: 20 }[mode];
    run(Q, { dur, hz: 240, maxB: NB, ns: 10, W, tail: 3.2,
      pre(t, h) { const m0 = M[0], m1 = M[1];
        if (mode === 'push') { m0.x = Math.sin(t * 0.9) * 2.4 * Math.min(1, t / 2); m0.y = Math.sin(t * 1.37 + 1) * 2.4 * Math.min(1, t / 2); } else if (mode === 'coins') { const a = t * 0.75; m0.x = Math.cos(a) * (0.6 + 2.4 * Math.abs(Math.sin(t * 0.21))); m0.y = Math.sin(a) * (0.6 + 2.4 * Math.abs(Math.sin(t * 0.21))); }
        else if (two) { const a = t * (mode === 'race' ? 0.5 : 0); m0.x = Math.cos(a) * -2.6; m0.y = Math.sin(a) * -2.6; m1.x = -m0.x; m1.y = -m0.y; } else if (mode === 'flip') pol = Math.floor(t / 2.5) % 2 ? -1 : 1; else if (mode === 'giant') Rg = 0.5 + t * 0.055;
        else if (mode === 'maze') { const tg = MZ[Math.min(wp, MZ.length - 1)], dx = tg[0] - m0.x, dy = tg[1] - m0.y, d = Math.hypot(dx, dy); if (t < 0.01) { m0.x = B[0].x; m0.y = B[0].y; } else if (d < 0.08) { if (Math.hypot(B[0].x - m0.x, B[0].y - m0.y) < 0.45 && wp < MZ.length - 1) wp++; } else { const sp = (1.4 + (seed % 5) * 0.12) * h; m0.x += dx / d * Math.min(d, sp); m0.y += dy / d * Math.min(d, sp); } }
        const s1 = mode === 'duo' ? 1 + 0.9 * Math.sin(t * 0.8 + seed) : 1, s2 = mode === 'duo' ? 1 + 0.9 * Math.sin(t * 0.63 + seed * 2 + 2) : 1;
        for (const b of B) { if (!b.on || b.st >= 0) continue; let fx = 0, fy = 0; const mg = two ? [[m0, s1, 0], [m1, s2, 1]] : [[m0, 1, 0]];
          for (const [m, sk, mi] of mg) { const dx = m.x - b.x, dy = m.y - b.y, d = Math.hypot(dx, dy) || 1e-6, rc = mode === 'giant' ? Rg : 0.55;
            if (mode === 'maze') { fx += dx * 30; fy += dy * 30; continue; }
            if (mode === 'trap') { const rr = 0.6 + t * 0.07; if (d < rr && Math.hypot(b.vx, b.vy) < 9) { b.st = t; b.vx = b.vy = 0; left--; ev.push([t, -1, b.x, b.y]); } continue; }
            let k = mode === 'push' ? -2.4 / (d * d + 0.4) : mode === 'coins' ? (d < 1.0 ? 26 : 0) : mode === 'flip' ? pol * 7 / (d + 0.4) : mode === 'giant' ? (d < Rg * 2.6 ? 1.3 * Rg / (d * b.r * 6 + 0.3) : 0) : mode === 'pull' ? 1.5 / (d + 0.5) * Math.min(1, t / 8) : 1.5 * sk / (d * d + 0.4);
            fx += dx / d * k; fy += dy / d * k;
            if (mode !== 'push' && mode !== 'flip' && d < rc + b.r) { if (mode === 'coins') { b.on = 0; cnt++; ev.push([t, cnt, b.x, b.y]); } else { b.st = t; b.own = mi; b.vx = b.vy = 0; cnt++; cnts[mi]++; if (mode === 'pull' || mode === 'giant') { b.fz = 1; } else b.on = 0; ev.push([t, cnt, b.x, b.y]); } } }
          if (mode === 'pull' || mode === 'giant') for (const c of B) if (c.fz && c !== b && Math.hypot(c.x - b.x, c.y - b.y) < c.r + b.r + 0.012) { b.st = t; b.fz = 1; b.vx = b.vy = 0; cnt++; ev.push([t, cnt, b.x, b.y]); break; }
          if (b.st >= 0) continue; b.vx += fx * h; b.vy += fy * h; const k = 1 - (mode === 'trap' ? 0 : mode === 'maze' ? 9 : 1.6) * h; b.vx *= k; b.vy *= k;
          const d0 = Math.hypot(b.x, b.y); if (mode === 'push') { if (d0 > RT + 0.1) { b.on = 0; left--; ev.push([t, -1, b.x, b.y]); } } else if (mode !== 'maze' && d0 > RT - b.r) { const nx = b.x / d0, ny = b.y / d0, vn = b.vx * nx + b.vy * ny; b.x = nx * (RT - b.r); b.y = ny * (RT - b.r); if (vn > 0) { b.vx -= 2 * vn * nx; b.vy -= 2 * vn * ny; } }
          if (mode === 'trap') { const sp = Math.hypot(b.vx, b.vy) || 1, ts = 3.2 + t * 0.02; b.vx *= ts / sp; b.vy *= ts / sp; } } },
      post(t) { if (W.end >= 0) return; const free = B.filter(b => b.on && b.st < 0).length;
        if (mode === 'trap') { if (free <= 1) { win = B.findIndex(b => b.on && b.st < 0); W.end = t; } } else if (mode === 'maze') { if (B[0].y > 3.6) W.end = t; } else if (mode === 'duo' || mode === 'race' || mode === 'pull' || mode === 'giant' || mode === 'coins') { if (free === 0) W.end = t; } else if (mode === 'push') { if (left <= 3) W.end = t; }
        if (W.end < 0 && t > dur - 3.6) { W.end = t; if (mode === 'trap') win = B.findIndex(b => b.on && b.st < 0); } },
      snap(a) { a[0] = cnt; a[1] = cnts[0]; a[2] = cnts[1]; a[3] = left; a[4] = pol; a[5] = M[0].x; a[6] = M[0].y; a[7] = M[1].x; a[8] = M[1].y; a[9] = Rg; } });
    if (mode === 'dust') { Q.D = []; for (let i = 0; i < 520; i++) { const a = R() * TAU, d = Math.sqrt(R()) * 3.5; Q.D.push([Math.cos(a) * d, Math.sin(a) * d, R()]); } }
    Q.mode = mode; Q.RT = RT; Q.two = two; Q.MZ = MZ; Q.win = win; Q.fin = [cnt, cnts[0], cnts[1], left]; Q.info = () => 'cnt=' + cnt + ' ' + cnts.join(':') + ' left=' + left + ' win=' + win; TT(Q, o, MG_T); },
  frame(Q, t, vert, CO, en) {
    const O = [], f = fidx(Q, t), mb = Q.mb, st = f * Q.ns, S = Q.ST, W = Q.W, T = en ? 1 : 0, mode = Q.mode, done = Q.end >= 0 && t >= Q.end, Y = 0.4, RT = Q.RT; let hud = '', big = '';
    if (mode === 'maze') { O.push({ t: 'box', p: [0, Y - 0.1, -0.2], size: [5.6, 0.2, 8.6], col: '#2a3350', mat: 'plain', shadow: false }); for (const s of W.S) { const a = s.a, b = s.b, Lg = Math.hypot(b[0] - a[0], b[1] - a[1]); O.push({ t: 'box', p: [(a[0] + b[0]) / 2, Y + 0.18, (a[1] + b[1]) / 2], size: [0.12, 0.36, Lg + 0.1], rot: [Math.atan2(b[0] - a[0], b[1] - a[1]), 0, 0], col: '#8a90a8', mat: 'plain', shadow: false }); } O.push({ t: 'box', p: [Q.MZ[Q.MZ.length - 1][0], Y + 0.02, 3.3], size: [0.9, 0.04, 0.3], col: '#35ff7a', mat: 'glow', shadow: false }); }
    else { O.push({ t: 'ball', p: [0, Y - 0.15, 0], r: [RT + 0.1, 0.15, RT + 0.1], col: mode === 'dust' ? '#e9e4d6' : '#2a3350', mat: 'plain' }); if (mode !== 'push') hring(O, 0, Y + 0.08, 0, RT + 0.1, 0.16, 0.2, 44, '#5a5f78'); }
    const mag = (x, z, sc, c1, c2, ang) => { const cs = Math.cos(ang || 0), sn = Math.sin(ang || 0); O.push({ t: 'box', p: [x - cs * 0.3 * sc, Y + 0.25 * sc, z - sn * 0.3 * sc], size: [0.6 * sc, 0.5 * sc, 0.5 * sc], rot: [-(ang || 0), 0, 0], col: c1, mat: 'plain', shadow: false }); O.push({ t: 'box', p: [x + cs * 0.3 * sc, Y + 0.25 * sc, z + sn * 0.3 * sc], size: [0.6 * sc, 0.5 * sc, 0.5 * sc], rot: [-(ang || 0), 0, 0], col: c2, mat: 'plain', shadow: false }); };
    const pol = S[st + 4] || 1, Rg = S[st + 9] || 0.6;
    if (mode === 'dust') { const a1 = t * 0.35, P1 = [Math.cos(a1) * 1.3, Math.sin(a1) * 1.3], P2 = [-P1[0], -P1[1]]; mag(0, 0, 2.15, '#e8382e', '#2f7af0', a1 + Math.PI);
      for (const d of Q.D) { const ax = d[0] - P1[0], ay = d[1] - P1[1], bx = d[0] - P2[0], by = d[1] - P2[1], ra = Math.pow(ax * ax + ay * ay + 0.05, 1.5), rb = Math.pow(bx * bx + by * by + 0.05, 1.5), fx = ax / ra - bx / rb, fy = ay / ra - by / rb; if (Math.abs(d[0] * Math.cos(a1) + d[1] * Math.sin(a1)) < 1.45 && Math.abs(-d[0] * Math.sin(a1) + d[1] * Math.cos(a1)) < 0.6) continue; O.push({ t: 'box', p: [d[0], Y + 0.02, d[1]], size: [0.035, 0.03, 0.2], rot: [Math.atan2(fx, fy), 0, 0], col: '#3a3d48', mat: 'plain', shadow: false }); } }
    else if (Q.two) { mag(S[st + 5], S[st + 6], 1, '#e8382e', '#c02a22', 0); mag(S[st + 7], S[st + 8], 1, '#2f7af0', '#2460c8', 0); }
    else if (mode === 'trap') { O.push({ t: 'ball', p: [0, Y + 0.01, 0], r: [0.6 + t * 0.07, 0.012, 0.6 + t * 0.07], col: '#5a1f2a', mat: 'plain', low: true }); mag(0, 0, 0.9, '#e8382e', '#2f7af0', t * 0.6); }
    else if (mode === 'maze') O.push({ t: 'ball', p: [S[st + 5], Y + 0.9, S[st + 6]], r: [0.3, 0.12, 0.3], col: '#e8382e', mat: 'glow', low: true });
    else mag(S[st + 5], S[st + 6], mode === 'giant' ? Rg / 0.55 : 1, pol > 0 ? '#e8382e' : '#2f7af0', pol > 0 ? '#2f7af0' : '#e8382e', mode === 'flip' ? 0 : t * 0.4);
    for (let i = 0; i < mb; i++) { const b = W.B[i], q = (f * mb + i) * 3, r = Q.BX[q + 2]; if (r <= 0 || mode === 'dust') continue; const caught = b.st >= 0 && t >= b.st; if (mode === 'coins') O.push({ t: 'ball', p: [Q.BX[q], Y + 0.04, Q.BX[q + 1]], r: [r, 0.03, r], col: '#ffcc33', mat: 'plain', low: true }); else O.push({ t: 'ball', p: [Q.BX[q], Y + r, Q.BX[q + 1]], r, col: mode === 'trap' && caught ? '#55586a' : b.col, mat: 'plain', low: mb > 30 }); }
    sparks(O, Q.ev, t, (x, y, z) => [x, Y + 0.3 + z * 0.4, y], mb > 30 ? 3 : 1);
    const c = camT(0, 0, (mode === 'maze' ? 3.5 : RT + 0.5), vert, CO, t, mode === 'maze' ? 1.3 : 1.0, mode === 'maze' || mode === 'dust' ? 0 : 0.04); c.look[1] = Y;
    if (mode === 'pull' || mode === 'giant') { hud = (T ? 'STUCK: ' : 'ПРИМАГНИТИЛОСЬ: ') + S[st] + ' / ' + mb; if (done) big = Q.fin[0] >= mb ? (T ? 'ALL OF THEM!' : 'ВСЕ ДО ОДНОГО!') : (T ? 'STUCK: ' : 'ПРИМАГНИТИЛОСЬ: ') + Q.fin[0]; }
    else if (mode === 'push') { hud = (T ? 'LEFT: ' : 'ОСТАЛОСЬ: ') + S[st + 3]; if (done) big = (T ? 'SURVIVED: ' : 'УДЕРЖАЛИСЬ: ') + Q.fin[3]; }
    else if (mode === 'coins') { hud = (T ? 'COINS: ' : 'МОНЕТ: ') + S[st] + ' / ' + mb; if (done) big = (T ? 'COLLECTED: ' : 'СОБРАНО: ') + Q.fin[0]; }
    else if (Q.two) { hud = (T ? 'RED ' : 'КРАСНЫЙ ') + S[st + 1] + ' : ' + S[st + 2] + (T ? ' BLUE' : ' СИНИЙ'); if (done) big = Q.fin[1] === Q.fin[2] ? (T ? 'DRAW' : 'НИЧЬЯ') : Q.fin[1] > Q.fin[2] ? (T ? 'RED WINS!' : 'ПОБЕДИЛ КРАСНЫЙ!') : (T ? 'BLUE WINS!' : 'ПОБЕДИЛ СИНИЙ!'); }
    else if (mode === 'flip') hud = pol > 0 ? (T ? 'POLE: ATTRACT' : 'ПОЛЮС: ПРИТЯГИВАЕТ') : (T ? 'POLE: REPEL' : 'ПОЛЮС: ОТТАЛКИВАЕТ');
    else if (mode === 'maze') { if (done) big = T ? 'EXIT FOUND!' : 'ВЫХОД НАЙДЕН!'; else hud = T ? 'FOLLOW THE MAGNET' : 'ШАР ИДЁТ ЗА МАГНИТОМ'; }
    else if (mode === 'trap') { hud = (T ? 'FREE: ' : 'НА СВОБОДЕ: ') + S[st + 3]; if (done && Q.win >= 0) big = (T ? 'WINNER: ' : 'ПОБЕДИЛ: ') + NM[Q.win][T].toUpperCase(); }
    else if (mode === 'dust') hud = T ? '520 IRON FILINGS' : '520 ЖЕЛЕЗНЫХ ОПИЛОК';
    return { O, eye: c.eye, look: c.look, hud, big, sky: 'night', ground: 'floor' }; } };
window.G3H = { cl, sm, rnd, hue, NM, TAU, phys, run, fidx, seg3, camV, camT, sparks, hring, dSeg, lastAlive };      // общие помощники для games2.js и дальше
})();
