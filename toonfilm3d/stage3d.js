// NBS TOON 3D: сцена для «Мультиков без расхода» на собственном WebGL-движке gl3d (настоящая геометрия, свет, перспектива).
// Тот же план режиссёра, что и в 2D: шоты, герои, действия, места, камера, слова. frame(t) -> JPEG dataURL.
(function () {
'use strict';
let PLAN3 = null, S3D = {}, OV = null, OX = null;
const INDOOR = new Set('home kitchen bedroom classroom office hospital shop cafe prison lab library court temple factory gym stage bank garage palace train'.split(' '));
const SKIN = ['#f1c9a5', '#e6b58d', '#d9a076', '#f5d3b3'];
const BEAST = { '🐺': ['#8d8f96', 0.75, 1], '🦊': ['#d9772b', 0.6, 1], '🐻': ['#7a5132', 1.15, 0], '🐰': ['#f2f0ea', 0.42, 3], '🐇': ['#f2f0ea', 0.42, 3], '🐕': ['#c79a5e', 0.62, 2], '🐶': ['#c79a5e', 0.62, 2], '🐈': ['#e39a3c', 0.42, 1], '🐱': ['#e39a3c', 0.42, 1],
  '🦁': ['#d7a441', 0.95, 4], '🐯': ['#e08a2c', 0.95, 0], '🐅': ['#e08a2c', 0.95, 0], '🐎': ['#7b4a2a', 1.35, 1], '🐴': ['#7b4a2a', 1.35, 1], '🐪': ['#cfa76a', 1.5, 5], '🐫': ['#cfa76a', 1.5, 5], '🐄': ['#f0ece4', 1.2, 0], '🐮': ['#f0ece4', 1.2, 0],
  '🐂': ['#6b4630', 1.25, 0], '🐑': ['#f4f1ea', 0.7, 6], '🐐': ['#b9b3a8', 0.7, 1], '🐭': ['#a9a9b2', 0.22, 0], '🐁': ['#a9a9b2', 0.22, 0], '🐘': ['#9aa0aa', 1.9, 7], '🐒': ['#8a5a3a', 0.6, 0], '🦌': ['#a06a3c', 1.15, 1], '🫏': ['#9b958c', 0.95, 3],
  '🦔': ['#7c5a3e', 0.24, 0], '🐿️': ['#b8652c', 0.26, 1], '🐢': ['#5f8f4a', 0.3, 0], '🐸': ['#5aa64a', 0.24, 0], '🦖': ['#5d9a52', 1.8, 0], '🦕': ['#5d9a52', 2.0, 0], '🐗': ['#6a5244', 0.7, 0], '🐷': ['#f0b2b2', 0.6, 0], '🐖': ['#f0b2b2', 0.6, 0] };
const rnd3 = s => { let a = (s * 9301 + 49297) % 233280; return () => (a = (a * 9301 + 49297) % 233280) / 233280; };
const add = (a, b, k) => [a[0] + b[0] * (k ?? 1), a[1] + b[1] * (k ?? 1), a[2] + b[2] * (k ?? 1)];
const cl = (v, a, b) => Math.max(a, Math.min(b, v));
const sm = u => { u = cl(u, 0, 1); return u * u * (3 - 2 * u); };
function shade3(c, k) { const n = parseInt(c.slice(1), 16), f = v => cl(Math.round(v * (1 + k)), 0, 255); return '#' + [f(n >> 16), f((n >> 8) & 255), f(n & 255)].map(v => v.toString(16).padStart(2, '0')).join(''); }

// ---------------------------------------------------------------- позы: углы суставов (скелет: бёдра, колени, плечи, локти, наклон корпуса)
function pose3(act, a, moving, run) {
  const s = Math.sin, P = { aL: [0.08 * s(a * 1.6), 0.15], aR: [-0.08 * s(a * 1.6), 0.15], lL: [0, 0], lR: [0, 0], lean: 0, y: 0, tilt: 0, head: 0, spread: 0.12, sit: 0 };
  if (moving) { const ph = a * (run ? 11 : 7), k = run ? 0.9 : 0.5; P.lL = [k * s(ph), Math.max(0, -s(ph + 0.6)) * (run ? 1.3 : 0.7)]; P.lR = [-k * s(ph), Math.max(0, s(ph + 0.6)) * (run ? 1.3 : 0.7)];
    P.aL = [-k * 0.9 * s(ph), run ? 1.3 : 0.3]; P.aR = [k * 0.9 * s(ph), run ? 1.3 : 0.3]; P.lean = run ? 0.22 : 0.05; P.y = Math.abs(s(ph)) * (run ? 0.07 : 0.03); return P; }
  switch (act) {
    case 'talk': case 'teach': case 'shout': P.aR = [0.9 + 0.35 * s(a * 5), 1.2 + 0.3 * s(a * 3.3)]; P.aL = [0.25 + 0.1 * s(a * 2.3), 0.5]; P.head = 0.06 * s(a * 4); break;
    case 'sit': case 'ride': case 'fish': P.sit = 1; P.lL = [1.5, 1.5]; P.lR = [1.5, 1.5]; P.aL = [0.5, 0.9]; P.aR = [0.5, 0.9]; break;
    case 'sleep': case 'lie': case 'dead': P.tilt = 1.5; break;
    case 'fall': P.tilt = 1.5 * sm(a / 0.6); P.aL = [2.4, 0.3]; P.aR = [2.4, 0.3]; break;
    case 'stagger': case 'cough': P.lean = 0.3 + 0.1 * s(a * 5); P.aR = [1.8, 2.2]; break;
    case 'scared': case 'shiver': P.aL = [2.3, 1.7]; P.aR = [2.3, 1.7]; P.lean = -0.12; P.y = 0.01 * s(a * 40); break;
    case 'happy': case 'cheer': case 'laugh': case 'love': P.y = Math.abs(s(a * 6)) * 0.16; P.aL = [2.8, 0.2]; P.aR = [2.8, 0.2]; P.spread = 0.35; break;
    case 'dance': P.y = Math.abs(s(a * 7)) * 0.12; P.aL = [1.6 + 1.1 * s(a * 7), 0.6]; P.aR = [1.6 - 1.1 * s(a * 7), 0.6]; P.lL = [0.3 * s(a * 7), 0.3]; P.lR = [-0.3 * s(a * 7), 0.3]; break;
    case 'cry': case 'sad': P.aL = [2.1, 2.3]; P.aR = [2.1, 2.3]; P.lean = 0.25; P.head = 0.35; break;
    case 'angry': P.aL = [0.3, 1.7]; P.aR = [0.3, 1.7]; P.spread = 0.55; P.lean = 0.12; break;
    case 'think': case 'idea': P.aR = [1.5, 2.3]; P.head = 0.12; break;
    case 'point': case 'look': P.aR = [1.5, 0.05]; break;
    case 'wave': P.aR = [2.7 + 0.25 * s(a * 9), 0.5]; P.spread = 0.3; break;
    case 'give': case 'take': P.aR = [1.35 * sm(a / 0.5), 0.3]; break;
    case 'carry': case 'read': case 'cook': P.aL = [0.95, 1.3]; P.aR = [0.95, 1.3]; break;
    case 'push': case 'pull': P.aL = [1.4, 0.2]; P.aR = [1.4, 0.2]; P.lean = 0.35; P.lL = [0.4, 0.3]; P.lR = [-0.4, 0]; break;
    case 'dig': case 'build': case 'hit': case 'fight': case 'write': case 'shoot': P.aR = [1.3 + 0.9 * s(a * 6), 0.8]; P.lean = 0.15; break;
    case 'eat': case 'drink': case 'phone': P.aR = [1.9, 2.3 + 0.2 * s(a * 5)]; break;
    case 'bow': case 'pray': P.lean = 0.85 * sm(a / 0.5); break;
    case 'hug': case 'help': P.aL = [1.4, 0.4]; P.aR = [1.4, 0.4]; P.spread = 0.45; break;
    case 'swim': case 'fly': P.tilt = 1.25; P.aL = [2.6 + s(a * 6), 0.2]; P.aR = [2.6 - s(a * 6), 0.2]; P.lL = [0.3 * s(a * 8), 0]; P.lR = [-0.3 * s(a * 8), 0]; P.y = act === 'fly' ? 1.6 : 0.2; break;
    case 'climb': P.aL = [2.4 + 0.5 * s(a * 5), 0.8]; P.aR = [2.4 - 0.5 * s(a * 5), 0.8]; P.lL = [0.8 + 0.4 * s(a * 5), 1]; P.lR = [0.8 - 0.4 * s(a * 5), 1]; break;
    case 'stretch': P.aL = [3.0, 0.1]; P.aR = [3.0, 0.1]; P.spread = 0.3; break;
  }
  return P; }

// ---------------------------------------------------------------- человек из примитивов: трубки-конечности, корпус, голова, лицо, волосы, шапка
function human3(O, A, c, at, talkK, mat) {
  const R = (typeof ROLE !== 'undefined' && ROLE[A.role]) || {}, o = Object.assign({}, R, A.over || {}), hs = (o.h || 1), big = (o.hs || 1) * 1.18;
  const sc = 1.0 * hs, legL = 0.62 * sc, torso = 0.5 * sc, armL = 0.27 * sc, headR = 0.27 * sc * big, stout = o.stout ? 1.3 : 1;
  const yaw = c.dir3, f = [Math.sin(yaw), 0, Math.cos(yaw)], r = [Math.cos(yaw), 0, -Math.sin(yaw)], up = [0, 1, 0];
  const P = pose3(c.act3, at, c.moving, c.run), root = [c.x3, P.y, c.z3];
  const hipY = legL * (P.sit ? 0.52 : 1) - 0.02;
  const fwd = (ang, len) => add([0, -Math.cos(ang) * len, 0], f, Math.sin(ang) * len);
  let hip = add(root, up, hipY);
  let sh = add(add(hip, up, torso * Math.cos(P.lean)), f, torso * Math.sin(P.lean));
  let head = add(add(sh, up, headR * 1.15 + 0.03), f, Math.sin(P.lean + P.head) * 0.12);
  const pts = { hip, sh, head };
  const limb2 = (base, side, ang, bend, len, key) => { const j0 = add(base, r, side), d1 = add(fwd(ang[0], len), r, Math.sign(side) * Math.sin(P.spread) * len * (key[0] === 'a' ? 1 : 0.15));
    const j1 = add(j0, d1), j2 = add(j1, fwd(ang[0] + bend * ang[1], len)); pts[key] = [j0, j1, j2]; };
  limb2(sh, -0.17 * sc * stout, P.aL, 1, armL, 'aL'); limb2(sh, 0.17 * sc * stout, P.aR, 1, armL, 'aR');
  limb2(hip, -0.09 * sc, P.lL, -1, legL * 0.5, 'lL'); limb2(hip, 0.09 * sc, P.lR, -1, legL * 0.5, 'lR');
  if (P.tilt) { const ca = Math.cos(P.tilt), sa = Math.sin(P.tilt), rot = p => { const d = [p[0] - root[0], p[1] - root[1], p[2] - root[2]], df = d[0] * f[0] + d[2] * f[2], dr = d[0] * r[0] + d[2] * r[2], y = d[1] * ca - df * sa, ff = d[1] * sa + df * ca;
      return [root[0] + f[0] * -ff + r[0] * dr, root[1] + Math.max(0.1, y + 0.12), root[2] + f[2] * -ff + r[2] * dr]; };
    for (const k of Object.keys(pts)) pts[k] = Array.isArray(pts[k][0]) ? pts[k].map(rot) : rot(pts[k]); hip = pts.hip; sh = pts.sh; head = pts.head; }
  const skin = o.skin || SKIN[(A.seed || 0) % SKIN.length], tc = o.tc || ['#4a7fd0', '#d8483c', '#3f9a62', '#8a5ad0', '#e09a2c'][(A.seed || 0) % 5], pc = o.pc || '#34405a', long = o.top === 'robe' || o.top === 'dress' || o.top === 'coat';
  const L = (p, r0, r1, col) => O.push({ t: 'limb', pts: p, r0, r1, col, mat });
  L(pts.lL, 0.075 * sc, 0.06 * sc, long ? shade3(tc, -0.25) : pc); L(pts.lR, 0.075 * sc, 0.06 * sc, long ? shade3(tc, -0.25) : pc);
  for (const k of ['lL', 'lR']) O.push({ t: 'ball', p: add(add(pts[k][2], f, 0.05), up, 0.02), r: [0.07 * sc, 0.05 * sc, 0.07 * sc], col: '#2a2420', mat });
  L([hip, sh], 0.17 * sc * stout, 0.19 * sc * stout, tc);
  if (long && !P.tilt && !P.sit) L([add(hip, up, 0.1), add(root, up, 0.3 * sc)], 0.19 * sc * stout, 0.19 * sc * stout, tc);
  if (P.sit && !P.tilt) O.push({ t: 'box', p: [root[0] - f[0] * 0.05, hipY * 0.5 - 0.06, root[2] - f[2] * 0.05], size: [0.5 * sc, hipY - 0.12, 0.5 * sc], col: '#8a6238', mat });
  if (o.belt) L([add(hip, up, 0.06), add(hip, up, 0.12)], 0.195 * sc * stout, 0.195 * sc * stout, o.belt);
  if (o.cape) L([add(sh, f, -0.1), add(add(hip, f, -0.22), up, -0.25)], 0.16 * sc, 0.26 * sc, o.cape);
  L(pts.aL, 0.078 * sc, 0.062 * sc, tc); L(pts.aR, 0.078 * sc, 0.062 * sc, tc);
  for (const k of ['aL', 'aR']) O.push({ t: 'ball', p: pts[k][2], r: 0.075 * sc, col: skin, mat });
  O.push({ t: 'ball', p: head, r: headR, col: o.ghost ? '#e8f0ff' : o.robo ? '#aab4c0' : skin, mat, low: mat === 'facet' });
  // лицо: глаза, зрачки, рот (двигается по голосу)
  const ex = c.expr || 'neutral', wide = ex === 'scared' || ex === 'surprised' ? 1.35 : ex === 'angry' ? 0.8 : 1, eyeY = headR * 0.2;
  for (const sd of [-1, 1]) { const e = add(add(add(head, f, headR * 0.86), r, sd * headR * 0.36), up, eyeY);
    O.push({ t: 'ball', p: e, r: headR * 0.2 * wide, col: '#ffffff', mat: 'plain' }); O.push({ t: 'ball', p: add(e, f, headR * 0.15 * wide), r: headR * 0.11 * wide, col: '#17171d', mat: 'plain' }); }
  const smile = ex === 'happy' || ex === 'laugh' ? 1 : 0, mw = headR * (0.26 + 0.1 * smile), mh = headR * (0.04 + 0.15 * talkK + 0.05 * smile + (ex === 'scared' ? 0.1 : 0));
  O.push({ t: 'ball', p: add(add(head, f, headR * 0.84), up, -headR * 0.48), r: [mw * Math.abs(r[0]) + mh * 0.3, mh, mw * Math.abs(r[2]) + mh * 0.3], col: '#7a2430', mat: 'plain' });
  // волосы, борода, шапка
  const hc = o.hairc || ['#2a2420', '#5a3a22', '#1c1c22', '#a06a3c'][(A.seed || 0) % 4], grey = /old|grand|elder|sage/.test(A.role || '') ? '#d8d8d8' : hc;
  if (o.hair !== 'bald' && !o.robo) O.push({ t: 'ball', p: add(add(head, f, -headR * 0.22), up, headR * 0.2), r: headR * 1.02, col: grey, mat });
  if (o.hair === 'long' || o.fem) L([add(add(head, f, -headR * 0.5), up, headR * 0.2), add(add(sh, f, -0.12), up, -0.12)], headR * 0.75, headR * 0.5, grey);
  if (o.hair === 'bun') O.push({ t: 'ball', p: add(head, up, headR * 1.05), r: headR * 0.4, col: grey, mat });
  if (o.beard) L([add(add(head, f, headR * 0.5), up, -headR * 0.78), add(add(head, f, headR * 0.45), up, -headR * (o.beard === 'long' ? 1.9 : 1.15))], headR * 0.42, headR * 0.12, grey);
  const hat = o.hat, top = add(head, up, headR * 0.75), hcol = o.hc;
  if (P.tilt && hat) O.push({ t: 'ball', p: add(head, f, -headR * 0.3), r: headR * 1.05, col: hcol || '#8a6238', mat });
  else if (hat === 'crown') { O.push({ t: 'cyl', p: add(top, up, headR * 0.05), r: headR * 0.62, h: headR * 0.22, col: '#f2c230', mat }); for (let q = 0; q < 5; q++) O.push({ t: 'ball', p: [top[0] + Math.cos(q * 1.257) * headR * 0.58, top[1] + headR * 0.55, top[2] + Math.sin(q * 1.257) * headR * 0.58], r: headR * 0.12, col: '#f2c230', mat }); }
  else if (hat === 'saukele') L([top, add(top, up, headR * 1.3)], headR * 0.6, headR * 0.15, '#f2c230');
  else if (hat === 'chef' || hat === 'tophat') O.push({ t: 'cyl', p: add(top, up, -headR * 0.05), r: headR * 0.66, h: headR * 0.45, col: hcol || (hat === 'chef' ? '#f4f1ea' : '#22222a'), mat });
  else if (hat === 'kalpak' || hat === 'wizard') L([top, add(top, up, headR * (hat === 'wizard' ? 1.6 : 1.0))], headR * 0.8, headR * (hat === 'wizard' ? 0.05 : hat === 'kalpak' ? 0.35 : 0.8), hcol || (hat === 'kalpak' || hat === 'chef' ? '#f4f1ea' : hat === 'wizard' ? '#4a3a8a' : '#22222a'));
  else if (hat === 'straw' || hat === 'cowboy') { O.push({ t: 'ball', p: add(top, up, -headR * 0.05), r: [headR * 1.7, headR * 0.12, headR * 1.7], col: hcol || '#d9b45a', mat }); O.push({ t: 'ball', p: add(top, up, headR * 0.15), r: headR * 0.75, col: hcol || '#d9b45a', mat }); }
  else if (hat) O.push({ t: 'ball', p: add(top, up, -headR * 0.28), r: [headR * 1.08, headR * 0.82, headR * 1.08], col: hcol || ({ helmet: '#9aa3ad', army: '#5a6b3a', police: '#2a4a8a', nurse: '#ffffff', turban: '#f0e6d0', hood: '#2b2b33', hard: '#f2c230', astro: '#e8eef5', borik: '#8a3a2a', cap: '#c9543f', pirate: '#22222a', scarf: '#c9543f', veil: '#ffffff' }[hat] || '#555555'), mat });
  return { head, hand: pts.aR[2], top: add(head, up, headR * 2.1), r: 0.34 * sc * stout, h: sc }; }

// ---------------------------------------------------------------- зверь на четырёх ногах
function beast3(O, A, c, at, mat) {
  const B = BEAST[A.e]; if (!B) return null;
  const [col, size, kind] = B, yaw = c.dir3, f = [Math.sin(yaw), 0, Math.cos(yaw)], r = [Math.cos(yaw), 0, -Math.sin(yaw)], up = [0, 1, 0];
  const len = size * 0.55, h = size * 0.5, br = size * 0.2, ph = at * (c.run ? 12 : 7), mv = c.moving ? 1 : 0, bob = mv * Math.abs(Math.sin(ph)) * 0.04 * size + (c.act3 === 'happy' ? Math.abs(Math.sin(at * 7)) * 0.1 : 0);
  const root = [c.x3, bob, c.z3], mid = add(root, up, h), front = add(mid, f, len * 0.5), back = add(mid, f, -len * 0.5), dark = shade3(col, -0.22);
  const L = (p, r0, r1, cc) => O.push({ t: 'limb', pts: p, r0, r1, col: cc || col, mat });
  for (const [bp, sd, k] of [[front, -1, 0], [front, 1, 3.14], [back, -1, 3.14], [back, 1, 0]]) { const sw = mv * 0.35 * Math.sin(ph + k) * size, top = add(bp, r, sd * br * 0.6); L([top, [top[0] + f[0] * sw, root[1] + 0.02, top[2] + f[2] * sw]], br * 0.38, br * 0.3, dark); }
  L([back, front], br * (kind === 6 ? 1.35 : 1.05), br * (kind === 6 ? 1.3 : 0.95));
  const neck = add(add(front, up, h * (kind === 5 || kind === 1 && size > 1.2 ? 0.75 : 0.35)), f, len * 0.22), hr = br * (kind === 7 ? 1.25 : 1.0);
  L([front, neck], br * 0.7, br * 0.55); O.push({ t: 'ball', p: neck, r: hr, col, mat });
  O.push({ t: 'ball', p: add(add(neck, f, hr * 0.85), up, -hr * 0.2), r: hr * 0.55, col: kind === 6 ? '#3a3230' : shade3(col, 0.12), mat });
  for (const sd of [-1, 1]) { const e = add(add(add(neck, f, hr * 0.7), r, sd * hr * 0.45), up, hr * 0.3); O.push({ t: 'ball', p: e, r: hr * 0.16, col: '#17171d', mat: 'plain' });
    const ear = add(add(neck, r, sd * hr * 0.6), up, hr * 0.8); if (kind === 3) L([ear, add(ear, up, hr * 1.6)], hr * 0.2, hr * 0.12); else if (kind === 7) O.push({ t: 'ball', p: add(ear, up, -hr * 0.5), r: [hr * 0.3 + Math.abs(r[0]) * hr * 0.5, hr * 0.8, hr * 0.3 + Math.abs(r[2]) * hr * 0.5], col: dark, mat }); else O.push({ t: 'ball', p: ear, r: hr * (kind === 1 ? 0.3 : 0.24), col: dark, mat }); }
  if (kind === 4) O.push({ t: 'ball', p: add(neck, f, -hr * 0.3), r: hr * 1.35, col: '#9a6a22', mat });
  if (kind === 5) O.push({ t: 'ball', p: add(mid, up, br * 1.1), r: [br * 0.9, br * 0.9, br * 0.9], col, mat });
  if (kind === 7) L([add(neck, f, hr), add(add(neck, f, hr * 1.6), up, -h * 0.7)], hr * 0.3, hr * 0.18);
  L([back, add(add(back, f, -len * 0.45), up, kind === 2 ? 0.25 * size : -0.1 * size + 0.05 * Math.sin(at * 5) * size)], br * 0.22, br * 0.1, dark);
  return { head: neck, hand: neck, top: add(neck, up, hr * 2.2), r: size * 0.45, h: size }; }

// ---------------------------------------------------------------- мир: земля, небо и объекты места
function world3(loc, seed, mat) {
  const R = rnd3(seed * 7 + loc.length * 13 + 5), O = [], sh = [], ind = INDOOR.has(loc);
  const box = (p, s, col, m) => O.push({ t: 'box', p, size: s, col, mat: m || mat, shadow: false }), cone = (p, rr, h, col) => O.push({ t: 'limb', pts: [p, [p[0], p[1] + h, p[2]]], r0: rr, r1: 0.03, col, mat });
  const tube = (p, rr, h, col) => O.push({ t: 'limb', pts: [p, [p[0], p[1] + h, p[2]]], r0: rr, r1: rr, col, mat });
  const tree = (x, z, s, pine) => { O.push({ t: 'tree', p: [x, 0, z], s, kind: pine ? 'pine' : 'leaf' }); };
  const house = (x, z, w, h, col) => { box([x, h / 2, z], [w, h, w * 0.9], col); cone([x, h, z], w * 0.78, h * 0.6, '#a8503a'); box([x, h * 0.3, z + w * 0.46], [w * 0.22, h * 0.6, 0.04], '#5a3a22'); sh.push([x, z, w * 0.8, 0.4]); };
  const tower = (x, z, w, h, col) => { box([x, h / 2, z], [w, h, w], col); const n = Math.floor(h / 1.1); for (let i = 0; i < n; i++) for (const dx of [-0.25, 0.25]) box([x + dx * w, 0.8 + i * 1.1, z + w * 0.505], [w * 0.22, 0.5, 0.03], '#cfe6ff', 'plain'); };
  let ground = 'grass', sky = null, fogEnd = 60;
  if (ind) { ground = 'floor'; const wc = { hospital: '#dfeaf0', classroom: '#e9e2c8', prison: '#8a8d92', palace: '#d9c7a0', office: '#dfe3ea', kitchen: '#f0e2c4', lab: '#e6eef2', bank: '#e5dcc6', temple: '#e9e0cc', factory: '#b9bcc2' }[loc] || '#e6d9bf';
    box([0, 2.2, -4.2], [18, 4.4, 0.3], wc); box([-8.5, 2.2, 0], [0.3, 4.4, 9], shade3(wc, -0.08)); box([8.5, 2.2, 0], [0.3, 4.4, 9], shade3(wc, -0.08)); box([0, 0.12, -4.0], [18, 0.24, 0.1], shade3(wc, -0.3));
    box([-3.5, 2.5, -4.02], [2.2, 1.6, 0.1], '#9fd0ff', 'plain'); box([-3.5, 2.5, -3.98], [0.08, 1.6, 0.06], '#ffffff', 'plain'); box([-3.5, 2.5, -3.98], [2.2, 0.08, 0.06], '#ffffff', 'plain');
    if (loc === 'classroom') { box([2.2, 2.4, -4.0], [4.2, 1.7, 0.1], '#2f5a45'); for (let i = 0; i < 3; i++) { box([-3 + i * 3, 0.75, -2.2], [1.6, 0.08, 0.8], '#b98a56'); box([-3 + i * 3, 0.37, -2.2], [1.4, 0.74, 0.08], '#8a6238'); } }
    else if (loc === 'palace' || loc === 'court' || loc === 'temple') { for (const x of [-6, -2.2, 2.2, 6]) tube([x, 0, -3.4], 0.3, 4.2, '#efe4c8'); box([0, 0.6, -3.2], [1.4, 1.2, 1.0], '#8e2438'); box([0, 1.8, -3.6], [1.4, 1.6, 0.2], '#c9a12e'); box([0, 0.02, 0], [2.4, 0.03, 7], '#a02a3a'); }
    else if (loc === 'hospital' || loc === 'bedroom') { box([3, 0.5, -2.6], [2.2, 0.4, 1.1], '#ffffff'); box([3.95, 0.8, -2.6], [0.4, 0.25, 0.9], '#cfe0f0'); box([3, 0.25, -2.6], [2.2, 0.3, 1.1], '#8a9aa8'); }
    else if (loc === 'prison') { for (let i = -5; i <= 5; i++) tube([i * 0.5, 0, -1.6], 0.04, 4.2, '#4a4d52'); }
    else if (loc === 'shop' || loc === 'library' || loc === 'bank' || loc === 'lab') { for (const x of [-5.5, 4.5]) { box([x, 1.4, -3.7], [2.4, 2.8, 0.6], '#8a6238'); for (let j = 0; j < 3; j++) for (let i = 0; i < 5; i++) box([x - 0.9 + i * 0.45, 0.55 + j * 0.9, -3.38], [0.3, 0.5, 0.2], ['#c9543f', '#3f7fbf', '#e0b030', '#4a9a62', '#8a5ad0'][(i + j) % 5]); } box([0.5, 0.5, -2.4], [3, 1.0, 0.8], '#b98a56'); }
    else { box([3.2, 0.42, -2.9], [2.4, 0.84, 1.0], '#5a7ab0'); box([3.2, 1.0, -3.3], [2.4, 0.9, 0.25], '#4a6a9c'); box([-5.5, 0.4, -3.0], [1.4, 0.8, 0.9], '#8a6238'); }
    return { O, sh, ground, sky: 'day', ind, fogEnd: 40, bg: '#cfd6dd' }; }
  const far = (n, zr, f2) => { for (let i = 0; i < n; i++) f2(-16 + 32 * (i + R() * 0.7) / n, -zr[0] - R() * zr[1], R()); };
  switch (loc) {
    case 'forest': case 'jungle': case 'park': case 'garden': far(loc === 'park' || loc === 'garden' ? 9 : 22, [4.5, 14], (x, z, q) => tree(x, z, 1.4 + q * 1.3, loc === 'forest' && q > 0.4)); for (let i = 0; i < 5; i++) O.push({ t: 'rock', p: [-7 + R() * 14, 0.1, -3 - R() * 3], s: 0.2 + R() * 0.25, seed: i + 1 });
      if (loc === 'park') { box([3.6, 0.45, -2.6], [2, 0.1, 0.5], '#8a6238'); box([3.6, 0.22, -2.6], [1.8, 0.44, 0.1], '#5a4028'); tube([-4, 0, -2.4], 0.05, 3, '#3a3a44'); O.push({ t: 'ball', p: [-4, 3.1, -2.4], r: 0.22, col: '#fff3c0', mat: 'glow' }); } break;
    case 'city': case 'market': case 'airport': case 'port': far(11, [7, 10], (x, z, q) => tower(x, z, 2.4 + q * 1.5, 5 + q * 9, ['#8e9cc0', '#7f8fb5', '#a7b1c8', '#9a8fb5'][Math.floor(q * 4)])); ground = 'stone';
      if (loc === 'market') for (let i = -1; i <= 1; i++) { box([i * 4.2, 0.5, -3], [2.4, 1, 1], '#b98a56'); box([i * 4.2, 2.3, -3], [2.8, 0.12, 1.5], ['#d8483c', '#f2c230', '#3f9a62'][i + 1]); for (const dx of [-1.2, 1.2]) tube([i * 4.2 + dx, 0, -3], 0.05, 2.3, '#5a4028'); }
      box([0, 0.01, 1.2], [40, 0.02, 2.6], '#55575e'); break;
    case 'village': case 'farm': case 'playground': far(5, [5, 5], (x, z, q) => house(x, z, 2.4 + q, 1.8 + q * 0.6, ['#e9d7b0', '#d9c39a', '#f0e2c4'][Math.floor(q * 3)])); far(6, [8, 9], (x, z, q) => tree(x, z, 1.5 + q, false));
      for (let i = -6; i <= 6; i++) { tube([i * 1.3, 0, -3.2], 0.05, 0.8, '#8a6238'); } box([0, 0.55, -3.2], [16.5, 0.07, 0.07], '#8a6238'); break;
    case 'steppe': case 'battlefield': far(3, [7, 6], (x, z, q) => { tube([x, 0, z], 1.6, 1.3, '#efe8d6'); cone([x, 1.3, z], 1.75, 0.9, '#d9c7a0'); box([x, 0.6, z + 1.6], [0.6, 1.2, 0.06], '#8e2438'); sh.push([x, z, 2, 0.4]); }); far(8, [14, 10], (x, z, q) => cone([x, -0.2, z], 5 + q * 4, 1.5 + q * 2, '#9aa86a'));
      for (let i = 0; i < 14; i++) O.push({ t: 'ball', p: [-9 + R() * 18, 0.05, -1 - R() * 6], r: [0.12, 0.2, 0.12], col: '#8aa04a', mat, low: true, shadow: false }); ground = 'grass'; break;
    case 'mountain': case 'volcano': case 'snow': far(7, [9, 10], (x, z, q) => { const h = 6 + q * 7; cone([x, -0.3, z], 4 + q * 3, h, loc === 'snow' ? '#dfe8f2' : '#7d7f88'); cone([x, h * 0.62 - 0.3, z], (4 + q * 3) * 0.4, h * 0.4, loc === 'volcano' ? '#d8483c' : '#ffffff'); });
      for (let i = 0; i < 8; i++) O.push({ t: 'rock', p: [-8 + R() * 16, 0.15, -2.5 - R() * 4], s: 0.3 + R() * 0.6, seed: i + 3 }); far(4, [5, 4], (x, z, q) => tree(x, z, 1.2 + q, true)); ground = loc === 'snow' ? 'snow' : 'dirt'; break;
    case 'desert': far(6, [8, 12], (x, z, q) => O.push({ t: 'ball', p: [x, -0.6, z], r: [6 + q * 4, 1.6 + q * 1.4, 4 + q * 3], col: '#e2c58a', mat, shadow: false })); for (let i = 0; i < 4; i++) { const x = -7 + R() * 14, z = -3 - R() * 4; tube([x, 0, z], 0.16, 1.5, '#4f8a4a'); tube([x + 0.3, 0.6, z], 0.1, 0.6, '#4f8a4a'); }
      ground = 'sand'; break;
    case 'beach': case 'sea': case 'island': case 'river': case 'ship': case 'underwater': box([0, 0.03, -14], [80, 0.06, 20], '#2f7fbf', 'plain'); if (loc === 'river') { far(8, [16, 6], (x, z, q) => tree(x, z, 1.5 + q, q > 0.5)); box([0, 0.02, -8.5], [80, 0.05, 9], '#2f7fbf', 'plain'); }
      else far(4, [3.5, 2], (x, z, q) => { tube([x, 0, z], 0.12, 2.6, '#8a6238'); for (let i = 0; i < 5; i++) O.push({ t: 'limb', pts: [[x, 2.6, z], [x + Math.cos(i * 1.26) * 1.1, 2.2, z + Math.sin(i * 1.26) * 1.1]], r0: 0.12, r1: 0.03, col: '#3f9a4a', mat }); });
      if (loc === 'ship') { box([0, 0.3, -1.5], [9, 0.6, 3.4], '#8a6238'); tube([0, 0.6, -1.5], 0.1, 4.2, '#5a4028'); box([0.9, 3.2, -1.5], [1.8, 2.2, 0.05], '#f4f1ea'); } ground = loc === 'river' ? 'grass' : 'sand'; break;
    case 'road': box([0, 0.01, 0.6], [60, 0.02, 3.4], '#6a6c72'); for (let i = -8; i <= 8; i++) box([i * 2.2, 0.03, 0.6], [1, 0.02, 0.12], '#f4f1ea'); far(9, [5, 9], (x, z, q) => tree(x, z, 1.4 + q, q > 0.6)); break;
    case 'cave': far(9, [4, 4], (x, z, q) => cone([x, -0.2, z], 1.4 + q * 2, 3 + q * 4, '#5a5450')); for (let i = 0; i < 8; i++) O.push({ t: 'rock', p: [-7 + R() * 14, 0.15, -2 - R() * 3], s: 0.3 + R() * 0.5, seed: i + 9 }); ground = 'stone'; sky = 'cave'; fogEnd = 26; break;
    case 'castle': far(1, [8, 0], () => { box([0, 2.5, -8], [14, 5, 1.2], '#9a9ca6'); for (const x of [-7, 7]) { tube([x, 0, -8], 1.4, 7, '#8a8c96'); cone([x, 7, -8], 1.7, 2.2, '#a8503a'); } box([0, 1.4, -7.38], [2.2, 2.8, 0.1], '#5a3a22'); for (let i = -6; i <= 6; i++) box([i, 5.25, -8], [0.5, 0.5, 1.2], '#9a9ca6'); }); far(5, [12, 6], (x, z, q) => tree(x, z, 1.5 + q, true)); break;
    case 'stadium': far(1, [9, 0], () => { for (let j = 0; j < 4; j++) box([0, 0.5 + j * 0.9, -8 - j * 1.1], [30, 0.9, 1.1], ['#c9543f', '#3f7fbf', '#e0b030', '#4a9a62'][j]); }); box([0, 0.01, 0], [0.12, 0.02, 12], '#ffffff', 'plain'); break;
    case 'cemetery': for (let i = 0; i < 9; i++) { const x = -8 + (i % 5) * 4 + R(), z = -3 - Math.floor(i / 5) * 3 - R(); box([x, 0.45, z], [0.6, 0.9, 0.15], '#8a8d92'); O.push({ t: 'ball', p: [x, 0.9, z], r: [0.3, 0.3, 0.075], col: '#8a8d92', mat }); } far(5, [9, 6], (x, z, q) => tree(x, z, 1.6 + q, true)); sky = 'dusk'; break;
    case 'space': for (let i = 0; i < 9; i++) O.push({ t: 'rock', p: [-8 + R() * 16, 0.2, -2 - R() * 8], s: 0.3 + R() * 0.9, seed: i + 20, col: '#8d8f96' }); O.push({ t: 'ball', p: [5, 9, -22], r: 3, col: '#4a8fd0', mat: 'noise', shadow: false }); ground = 'stone'; sky = 'space'; break;
    default: far(10, [6, 10], (x, z, q) => tree(x, z, 1.4 + q, q > 0.7)); }
  if (!ind && sky !== 'cave' && sky !== 'space') for (let i = 0; i < 5; i++) O.push({ t: 'cloud', p: [-14 + i * 7 + R() * 3, 9 + R() * 4, -18 - R() * 8], s: 1.6 + R() });
  return { O, sh, ground, sky, ind, fogEnd }; }

// ---------------------------------------------------------------- камера и кадр
function proj3(VP, p) { const x = VP[0] * p[0] + VP[4] * p[1] + VP[8] * p[2] + VP[12], y = VP[1] * p[0] + VP[5] * p[1] + VP[9] * p[2] + VP[13], w = VP[3] * p[0] + VP[7] * p[1] + VP[11] * p[2] + VP[15];
  return w <= 0.01 ? null : [(x / w * 0.5 + 0.5) * W, (1 - (y / w * 0.5 + 0.5)) * H, w]; }
function initPlan(p) { PLAN3 = p; S3D = {}; OV = document.createElement('canvas'); OV.width = W; OV.height = H; OX = OV.getContext('2d');
  let seed = 0; for (const id of Object.keys(p.actors)) p.actors[id].seed = seed++; }
function frame(t) {
  const P = PLAN3, st = P.s3 || {}, mat = st.mat || 'plain';
  let i = P.shots.findIndex(s => t < s.t1); if (i < 0) i = P.shots.length - 1;
  const sh = P.shots[i], at = t - sh.t0, u = cl(at / Math.max(0.1, sh.t1 - sh.t0), 0, 1), vert = H > W;
  const wk = sh.loc + '|' + (sh.seed || 0); if (!S3D[wk]) S3D[wk] = world3(sh.loc || 'park', (sh.seed || 0) + 1, mat); const Wd = S3D[wk];
  const O = [{ t: 'ground', kind: sh.weather === 'snow' ? 'snow' : Wd.ground, size: 70 }].concat(Wd.O), shadows = Wd.sh.slice(), marks = [];
  // говорит ли сейчас кто-то: рот открывается на словах
  let talkK = 0; for (const w of sh.words || []) if (t >= w[1] && t <= w[2]) talkK = 0.35 + 0.65 * Math.abs(Math.sin((t - w[1]) * 17));
  let cx = 0, cn = 0, tall = 1.5, xa = 1e9, xb = -1e9;
  for (const c of sh.cast || []) { const A = P.actors[c.id]; if (!A) continue;
    const mvT = c.move ? Math.min(sh.t1 - sh.t0, Math.max(0.6, Math.abs(c.x - (c.from ? c.from[0] : c.x)) / (c.move === 'run' ? 4.2 : 2.2))) : 0, mu = mvT ? sm(at / mvT) : 1, x0 = c.from ? cl(c.from[0], c.x - 3.4, c.x + 3.4) : c.x;
    c.x3 = (x0 + (c.x - x0) * (mvT ? cl(at / mvT, 0, 1) : 1)) * 1.25; c.z3 = (c.z || 0) * 0.9 + 0.4; c.moving = mvT > 0 && at < mvT; c.run = c.move === 'run';
    const face = c.moving ? Math.sign(c.x - x0) || c.dir : c.dir; c.dir3 = face > 0 ? 0.78 : -0.78; c.act3 = c.act || 'idle';
    const speak = (sh.speaker === c.id || (c.talk && !sh.speaker)) ? talkK : 0;
    const info = A.kind === 'human' ? human3(O, A, c, at + (A.seed || 0), speak, mat) : beast3(O, A, c, at + (A.seed || 0), mat);
    if (info) { shadows.push([c.x3, c.z3, info.r * 1.5, 0.5]); if (c.emote && at < 1.6) marks.push([info.top, c.emote, 0.5]); if (c.hold && (c.holdT === undefined || at >= c.holdT - sh.t0 - 0.05)) marks.push([info.hand, c.hold, 0.27]); tall = Math.max(tall, info.h * 1.6); }
    else marks.push([[c.x3, (A.e === '🦅' || A.e === '🐦' || A.e === '🦉' || A.e === '🐝') ? 2.2 + 0.2 * Math.sin(at * 4) : 0.45, c.z3], A.e || '❓', 0.9]);
    const tg = sh.cam && sh.cam.tgt; if (!tg || tg.includes(c.id)) { cx += c.x3; cn++; xa = Math.min(xa, c.x3); xb = Math.max(xb, c.x3); } }
  for (const pr of sh.props || []) { const px = pr.x * 1.25, pz = (pr.z || 0) * 0.9 - 0.3; if (pr.k === 'fire' || pr.e === '🔥') O.push({ t: 'fire', p: [px, 0, pz], s: (pr.size || 1) * 0.8, seed: 3 });
    else if (pr.e === '🌳' || pr.e === '🌲') O.push({ t: 'tree', p: [px, 0, pz - 1], s: 1.5, kind: pr.e === '🌲' ? 'pine' : 'leaf' }); else if (pr.e === '🪨') O.push({ t: 'rock', p: [px, 0.2, pz], s: 0.5, seed: 4 });
    else if (pr.e && (pr.t0 === undefined || t >= pr.t0)) marks.push([[px, 0.5 * (pr.size || 1), pz], pr.e, 0.8 * (pr.size || 1)]); }
  // камера: план, плавный наезд и облёт
  const ty = sh.cam ? sh.cam.type : 'full', D = { wide: 10, full: 7.2, two: 5.8, medium: 4.4, close: 3.1 }[ty] || 7.2, k = vert ? 1.18 : 0.8, tx = cn ? cx / cn : 0;
  const fov0 = st.iso ? 13 : st.mini ? 26 : 40, need = cn > 1 ? ((xb - xa) / 2 + 0.75) / (Math.tan(fov0 * Math.PI / 360) * W / H) : 0;      // все герои кадра должны помещаться по ширине
  const orb = ((sh.seed || 0) % 3 - 1) * 0.16 + (i % 2 ? 0.1 : -0.1) + 0.07 * Math.sin(t * 0.35), dist = Math.max(D * k * (1 - 0.07 * u) * (st.iso ? 2.5 : 1), need), hgt = st.iso ? dist * 0.62 : st.mini ? dist * 0.5 : (ty === 'close' ? tall * 0.78 : 1.25 + D * 0.07);
  const look = [tx, ty === 'close' ? tall * 0.72 : ty === 'medium' ? tall * 0.62 : 1.15, 0.3], CO = window.CAMO || { yaw: 0, zoom: 1, pitch: 0 }, eye = [tx + Math.sin(orb + CO.yaw) * dist / CO.zoom, hgt + CO.pitch * dist, look[2] + Math.cos(orb + CO.yaw) * dist / CO.zoom], fov = st.iso ? 13 : st.mini ? 26 : 40;
  const time = st.time || sh.time || 'day', sky = Wd.sky || ({ night: 'night', sunset: 'sunset', evening: 'sunset', dusk: 'dusk', morning: 'day', dawn: 'sunset' }[time] || 'day');
  const S = { t, cam: { e: eye, c: look, fov }, sky: Wd.ind ? 'day' : sky, objs: O, shadowsAt: shadows, fogEnd: st.iso || st.mini ? 400 : Wd.fogEnd, q: 0.5, sun: sky === 'sunset' ? [-0.75, 0.32, 0.45] : [-0.45, 0.85, 0.55] };
  if (sky === 'night' && !Wd.ind) { S.ambient = [0.66, 0.68, 0.86]; S.sunK = 0.5; }
  if (Wd.ind) { S.bg = Wd.bg; S.ambient = sky === 'night' ? [0.5, 0.5, 0.62] : [0.92, 0.9, 0.86]; S.sunK = sky === 'night' ? 0.35 : 0.8; }
  renderScene(S);
  // слой поверх 3D: значки предметов, субтитры, заголовок
  const X = OX; X.setTransform(1, 0, 0, 1, 0, 0); X.filter = st.css || 'none'; X.drawImage(cv, 0, 0); X.filter = 'none';
  const VP = M.mul(M.persp(fov * Math.PI / 180, W / H, 0.05, 500), M.look(eye, look, [0, 1, 0])); X.textAlign = 'center'; X.textBaseline = 'middle';
  for (const [p, e, sz] of marks) { const q = proj3(VP, p), q2 = proj3(VP, [p[0], p[1] + sz, p[2]]); if (!q || !q2) continue; const px = Math.max(14, Math.abs(q[1] - q2[1])); X.font = px + 'px "Segoe UI Emoji","Apple Color Emoji","Noto Color Emoji",sans-serif'; X.fillText(e, q[0], q[1] - px * 0.3); }
  if (st.bars) { X.fillStyle = '#000'; X.fillRect(0, 0, W, H * 0.07); X.fillRect(0, H * 0.93, W, H * 0.07); }
  const fs = Math.round(Math.min(W, H) * 0.062), F = px => '900 ' + px + 'px "Segoe UI","Arial Black",Arial,sans-serif';
  const stroke = (txt, x, y, px, col) => { X.font = F(px); X.lineJoin = 'round'; X.lineWidth = px * 0.22; X.strokeStyle = '#0c0c12'; X.strokeText(txt, x, y); X.fillStyle = col; X.fillText(txt, x, y); };
  if (sh.hud) stroke(String(sh.hud).toUpperCase(), W * 0.5, H * 0.1, fs * 0.6, '#ffd24a');
  if (P.title && t < 2.4) { const a = cl(Math.min(t / 0.3, (2.4 - t) / 0.4), 0, 1); X.globalAlpha = a; const words = P.title.toUpperCase().split(' '), lines = []; let cur = ''; for (const w of words) { if ((cur + ' ' + w).length > (vert ? 16 : 28) && cur) { lines.push(cur); cur = w; } else cur = cur ? cur + ' ' + w : w; } lines.push(cur);
    lines.forEach((ln, j) => stroke(ln, W / 2, H * 0.2 + j * fs * 1.25, fs, '#ffffff')); X.globalAlpha = 1; }
  if (P.captions !== false && sh.words && sh.words.length) { const ws = sh.words; let k0 = 0; for (let j = 0; j < ws.length; j++) if (t >= ws[j][1]) k0 = Math.floor(j / 3) * 3; const ch = ws.slice(k0, k0 + 3);
    if (t >= ch[0][1] - 0.1 && t <= ch[ch.length - 1][2] + 0.35) { X.font = F(fs); const sp = fs * 0.3, wd = ch.map(w => X.measureText(w[0].toUpperCase()).width); let x = W / 2 - (wd.reduce((a, b) => a + b, 0) + sp * (ch.length - 1)) / 2;
      ch.forEach((w, j) => { stroke(w[0].toUpperCase(), x + wd[j] / 2, H * (vert ? 0.76 : 0.84), fs, t >= w[1] && t <= w[2] + 0.05 ? '#ffd24a' : '#ffffff'); x += wd[j] + sp; }); } }
  if (P.fadeEnd && P.dur - t < 0.5) { X.fillStyle = 'rgba(0,0,0,' + cl(1 - (P.dur - t) / 0.5, 0, 1) + ')'; X.fillRect(0, 0, W, H); }
  return OV.toDataURL('image/jpeg', 0.92); }
// ---------------------------------------------------------------- картинки библиотеки: маленькая сцена из строки-описания (lib3d.py)
function xform3(objs, o, s, dy) { for (const q of objs) { const f = p => [o[0] + (p[0] - o[0]) * s, (p[1] - o[1]) * s + o[1] + dy, o[2] + (p[2] - o[2]) * s];
  if (q.pts) { q.pts = q.pts.map(f); q.r0 *= s; q.r1 *= s; } else if (q.p) { q.p = f(q.p); if (q.t === 'ball') q.r = Array.isArray(q.r) ? q.r.map(v => v * s) : q.r * s; if (q.size) q.size = q.size.map(v => v * s); } } return objs; }
const hex6 = c => c.length === 4 ? '#' + c[1] + c[1] + c[2] + c[2] + c[3] + c[3] : c;
function thumbScene(spec, t) {
  const O = [], sh = [], R = rnd3(spec.length * 31 + 7); let ground = 'grass', sky = 'day', cam = null; t = t || 0;
  const box = (p, s, col, m, rot) => O.push({ t: 'box', p, size: s, col, mat: m || 'plain', shadow: false, rot }), ball = (p, r, col, m) => O.push({ t: 'ball', p, r, col, mat: m || 'plain' });
  const cone = (x, y, z, r, h, col) => { if (r < 0.35) { O.push({ t: 'limb', pts: [[x, y, z], [x, y + h, z]], r0: r, r1: 0.02, col, mat: 'plain' }); return; }
    const m = r > 1.5 ? 40 : 18; for (let i = 0; i < m; i++) O.push({ t: 'cyl', p: [x, y + h * i / m, z], r: r * (1 - (i + 0.5) / m), h: h / m, col, mat: 'plain' }); };
  const tube = (a, b, r0, r1, col, m) => O.push({ t: 'limb', pts: [a, b], r0, r1, col, mat: m || 'plain' });
  const car = (x, z, col, s, y, big) => { const o = [], w = big ? 0.42 : 0.3, bh = big ? 0.75 : 0.42, L = big ? 2.3 : 2.1;
    o.push({ t: 'box', p: [x, w + bh / 2, z], size: [L, bh, 1.05], col, mat: 'plain', shadow: false }); o.push({ t: 'box', p: [x - (big ? 0.35 : 0.1), w + bh + 0.24, z], size: [big ? 1.0 : 1.15, 0.48, 0.95], col: shade3(col, -0.18), mat: 'plain', shadow: false });
    o.push({ t: 'box', p: [x - (big ? 0.35 : 0.1), w + bh + 0.26, z + 0.48], size: [big ? 0.8 : 0.95, 0.3, 0.02], col: '#cfe6ff', mat: 'plain', shadow: false });
    for (const dx of [-0.68, 0.68]) for (const dz of [-0.5, 0.5]) { o.push({ t: 'ball', p: [x + dx, w, z + dz], r: [w, w, w * 0.55], col: '#1c1c22', mat: 'plain' }); o.push({ t: 'ball', p: [x + dx, w, z + dz + Math.sign(dz) * w * 0.4], r: [w * 0.45, w * 0.45, w * 0.2], col: '#c9ccd4', mat: 'plain' }); }
    o.push({ t: 'ball', p: [x + L / 2, w + bh * 0.55, z + 0.3], r: 0.1, col: '#fff6c0', mat: 'glow' }); o.push({ t: 'ball', p: [x + L / 2, w + bh * 0.55, z - 0.3], r: 0.1, col: '#fff6c0', mat: 'glow' });
    xform3(o, [x, 0, z], s || 1, y || 0); for (const q of o) O.push(q); sh.push([x, z, 1.3 * (s || 1), y ? 0.25 : 0.5]); };
  for (let tok of spec.split(';')) { tok = tok.trim(); if (!tok) continue;
    if (tok.startsWith('g=')) { ground = tok.slice(2); continue; } if (tok.startsWith('sky=')) { sky = tok.slice(4); continue; } if (tok.startsWith('cam=')) { cam = tok.slice(4).split(',').map(Number); continue; }
    const a = tok.split(/\s+/), k = a[0], ci = a.findIndex(v => v[0] === '#'), col = hex6(ci > 0 ? a[ci] : '#999'), n = a.slice(1).map(v => (v[0] === '#' || isNaN(+v)) ? v : +v);
    if (k === 'X') { box([n[0], n[1], n[2]], [n[3], n[4], n[5]], col); if (n[1] - n[4] / 2 < 0.4 && n[4] > 0.3) sh.push([n[0], n[2], Math.min(3, Math.max(n[3], n[5]) * 0.6), 0.35]); }
    else if (k === 'B') { ball([n[0], n[1], n[2]], n[3], col); sh.push([n[0], n[2], n[3] * 1.1, n[1] < n[3] * 2 ? 0.45 : 0.2]); }
    else if (k === 'G') ball([n[0], n[1], n[2]], n[3], col, 'glow');
    else if (k === 'U' || k === 'K') { const five = ci === 6, x = n[0], y = five ? n[1] : (typeof n[5] === 'number' ? n[5] : 0), z = five ? n[2] : n[1], r = five ? n[3] : n[2], h = five ? n[4] : n[3];
      if (k === 'U') { O.push({ t: 'cyl', p: [x, y, z], r, h, col, mat: 'plain' }); ball([x, y + h, z], [r * 0.98, Math.min(0.05, r * 0.2), r * 0.98], shade3(col, 0.1)); } else cone(x, y, z, r, h, col);
      if (y < 0.5) sh.push([x, z, Math.min(3, r * 1.2), 0.35]); }
    else if (k === 'Y') ball([n[0], n[1], n[2]], [n[3], n[3], n[4] / 2], col);
    else if (k === 'E') { ball([n[0], n[1], n[2]], [n[3], n[4], n[5]], col); }
    else if (k === 'R' || k === 'O') { const hor = k === 'O' || n[1] < 0.35, m = n[4]; for (let i = 0; i < m; i++) { const an = i / m * 6.2832 + t * 0.6; ball(hor ? [n[0] + Math.cos(an) * n[3], n[1] + n[5] * 0.5, n[2] + Math.sin(an) * n[3]] : [n[0] + Math.cos(an) * n[3], n[1] + Math.sin(an) * n[3], n[2]], n[5], col); } }
    else if (k === 'D') { const y0 = typeof n[8] === 'number' ? n[8] : 0; for (let i = 0; i < n[2]; i++) box([n[0] + i * n[3], y0 + n[5] / 2, n[1]], [n[4], n[5], n[6]], i % 2 ? shade3(col, -0.12) : col); }
    else if (k === 'S') { const y0 = typeof n[5] === 'number' ? n[5] : 0; for (let i = 0; i < n[2]; i++) box([n[0] + (R() - 0.5) * 0.12, y0 + n[3] * (i + 0.5), n[1] + (R() - 0.5) * 0.12], [n[3], n[3] * 0.98, n[3]], i % 2 ? shade3(col, -0.14) : col); sh.push([n[0], n[1], n[3], 0.4]); }
    else if (k === 'h') { for (let i = 0; i < n[2]; i++) { const s = 0.16 + R() * 0.3; box([n[0] + (R() - 0.5) * 3.2, s / 2 + (R() < 0.3 ? R() * 1.6 : 0), n[1] + (R() - 0.5) * 2.2], [s, s, s], R() < 0.5 ? col : shade3(col, -0.2), 'plain', [R() * 3, R() * 3, R() * 3]); } }
    else if (k === 'C') car(n[0], n[1], col, typeof n[3] === 'number' ? n[3] : 1, typeof n[4] === 'number' ? n[4] : 0, false);
    else if (k === 'T') car(n[0], n[1], col, typeof n[3] === 'number' ? n[3] : 1.15, 0, true);
    else if (k === 'W') { const x = n[0], z = n[1], w = n[2], h = n[3]; box([x, h / 2, z], [w, h, w], col); const m = Math.floor(h / 1.1); for (let i = 0; i < m; i++) for (const dx of [-0.25, 0.25]) box([x + dx * w, 0.8 + i * 1.1, z + w * 0.505], [w * 0.22, 0.5, 0.03], sky === 'night' || sky === 'dusk' ? '#ffe9a0' : '#cfe6ff', sky === 'night' ? 'glow' : 'plain'); sh.push([x, z, w * 0.9, 0.4]); }
    else if (k === 'H') { const x = n[0], z = n[1], w = 1.7, h = 1.3; box([x, h / 2, z], [w, h, w * 0.9], '#e8d9b8'); cone(x, h, z, w * 0.8, h * 0.75, '#a8503a'); box([x, h * 0.3, z + w * 0.46], [w * 0.22, h * 0.6, 0.04], '#5a3a22'); box([x + w * 0.28, h * 0.6, z + w * 0.46], [w * 0.2, h * 0.24, 0.04], '#cfe6ff'); sh.push([x, z, w * 0.8, 0.4]); }
    else if (k === 'F') O.push({ t: 'fire', p: [n[0], 0, n[1]], s: n[2] || 1, seed: 3 });
    else if (k === 'c') O.push({ t: 'cloud', p: [n[0], n[1], n[2]], s: n[3] || 1 });
    else if (k === 'r') { O.push({ t: 'rock', p: [n[0], (n[2] || 0.5) * 0.4, n[1]], s: n[2] || 0.5, seed: Math.round(R() * 9) + 1, col: '#8a8c96' }); sh.push([n[0], n[1], (n[2] || 0.5) * 1.2, 0.35]); }
    else if (k === 't' || k === 'p') { O.push({ t: 'tree', p: [n[0], 0, n[1]], s: n[2] || 1.5, kind: k === 'p' ? 'pine' : 'leaf' }); sh.push([n[0], n[1], (n[2] || 1.5) * 0.6, 0.35]); }
    else if (k === 'M') { const o = [], c = { x3: n[1], z3: n[2], dir3: (n[4] || 1) > 0 ? 0.78 : -0.78, act3: n[3] === 'run' || n[3] === 'walk' ? 'idle' : n[3], moving: n[3] === 'run' || n[3] === 'walk', run: n[3] === 'run', expr: { scared: 'scared', shiver: 'scared', happy: 'happy', cheer: 'happy', angry: 'angry', sad: 'sad' }[n[3]] || 'neutral' };
      human3(o, { role: n[0], seed: Math.round(n[1] * 3 + 7) & 3 }, c, 0.33 + t, 0, 'plain'); xform3(o, [n[1], 0, n[2]], typeof n[6] === 'number' ? n[6] : 1, typeof n[5] === 'number' ? n[5] : 0); for (const q of o) O.push(q); sh.push([n[1], n[2], 0.5, n[5] ? 0.25 : 0.5]); }
    else if (k === 'A') { const o = [], c = { x3: n[1], z3: n[2], dir3: (n[3] || 1) > 0 ? 0.95 : -0.95, act3: 'idle', moving: false }, bs = BEAST[n[0]] ? BEAST[n[0]][1] : 1; if (typeof n[4] !== 'number') n[4] = Math.max(1, 0.8 / bs); const inf = beast3(o, { e: n[0] }, c, 0.3 + t, 'plain'); xform3(o, [n[1], 0, n[2]], n[4], 0); for (const q of o) O.push(q); if (inf) sh.push([n[1], n[2], inf.r * 1.4 * (typeof n[4] === 'number' ? n[4] : 1), 0.5]); }
  }
  const water = ground === 'water', G = [{ t: 'ground', kind: water ? 'sand' : ground, size: 70 }]; if (water) G.push({ t: 'box', p: [0, 0.02, 0], size: [140, 0.04, 140], col: '#2f7fbf', mat: 'plain', shadow: false });
  const d = cam ? cam[0] : 9.6, hg = cam ? cam[1] : 3.5, yaw = (cam ? cam[2] : 0.3) + (window.CAMO ? CAMO.yaw : 0), zm = window.CAMO ? CAMO.zoom : 1, look = [0, cam && cam[3] !== undefined ? cam[3] : 1.3, -0.8];
  const S = { t, cam: { e: [look[0] + Math.sin(yaw) * d / zm, hg + (window.CAMO ? CAMO.pitch * d : 0), look[2] + Math.cos(yaw) * d / zm], c: look, fov: 40 }, sky, objs: G.concat(O), shadowsAt: water ? [] : sh, fogEnd: 120, q: 0.5, sun: sky === 'sunset' ? [-0.75, 0.32, 0.45] : [-0.45, 0.85, 0.55] };
  if (sky === 'night' || sky === 'space' || sky === 'cave') { S.ambient = [0.7, 0.72, 0.88]; S.sunK = 0.55; }
  return S; }
window.thumb3d = (spec, t) => renderScene(thumbScene(spec, t));
window.CAMO = { yaw: 0, zoom: 1, pitch: 0 }; window.setCam = (yaw, zoom, pitch) => { window.CAMO = { yaw: +yaw || 0, zoom: +zoom || 1, pitch: +pitch || 0 }; };
// ---------------------------------------------------------------- игра 1: «Шар в кольце», 10 режимов. Физика считается шагами заранее и запоминается по кадрам.
const RING_MODES = ['grow', 'speed', 'multiply', 'escape', 'melody', 'shrink', 'duel', 'pattern', 'bricks', 'hundred'];
const RING_T = { grow: ['ШАР РАСТЁТ С КАЖДЫМ УДАРОМ', 'THE BALL GROWS WITH EVERY BOUNCE'], speed: ['КАЖДЫЙ УДАР — БЫСТРЕЕ', 'EVERY BOUNCE IS FASTER'], multiply: ['КАЖДЫЙ УДАР — НОВЫЙ ШАР', 'EVERY BOUNCE ADDS A BALL'],
  escape: ['СБЕЖИТ ЛИ ШАР ИЗ КОЛЕЦ?', 'CAN THE BALL ESCAPE?'], melody: ['ШАР ИГРАЕТ МЕЛОДИЮ', 'THE BALL PLAYS A MELODY'], shrink: ['КОЛЬЦО СЖИМАЕТСЯ', 'THE RING IS SHRINKING'], duel: ['КРАСНЫЙ ИЛИ СИНИЙ?', 'RED OR BLUE?'],
  pattern: ['ШАР РИСУЕТ УЗОР', 'THE BALL DRAWS A PATTERN'], bricks: ['РАЗБЕЙ ВСЕ КИРПИЧИ', 'BREAK ALL THE BRICKS'], hundred: ['ШАР ПРОТИВ 100 КОЛЕЦ', 'ONE BALL VS 100 RINGS'] };
const ringGap = (mode, q, t) => mode === 'duel' ? (t < 5 ? 0 : Math.min(q.gap, (t - 5) * 0.5) + 0.012 * t) : q.gap + 0.02 * t;
function ringInit(Q, seed, o) {
  const R = rnd3((seed || 1) * 17 + 3), mode = RING_MODES[cl((o.mode | 0), 0, 9)], fr = 60, hz = 240, h = 1 / hz, en = Q.en;
  const dur0 = { grow: 40, speed: 22, multiply: 22, escape: 46, melody: 28, shrink: 40, duel: 46, pattern: 22, bricks: 50, hundred: 44 }[mode];
  const maxB = mode === 'multiply' ? 300 : 2, nf = Math.ceil(dur0 * fr) + 3, BX = new Float32Array(nf * maxB * 3), RI = new Float32Array(nf), CN = new Float32Array(nf), KD = new Uint16Array(nf), ev = [], order = [];
  const g = mode === 'pattern' ? 0 : mode === 'melody' ? 4.0 : mode === 'bricks' ? 5.0 : 9.5; let lastSpawn = -1, Rin = mode === 'hundred' ? 0.62 : 3.2, hits = 0, kd = 0, end = -1, loser = -1, f = 0;
  const a0 = 0.5 + R() * 2.0, sp0 = mode === 'pattern' ? 7.5 : mode === 'hundred' ? 3.2 : 4.6;
  const B = [{ x: (R() - 0.5) * 0.5, y: 0.3, vx: Math.cos(a0) * sp0, vy: Math.sin(a0) * sp0 * 0.6, r: mode === 'hundred' ? 0.15 : 0.26, on: 1, last: -1, col: 0 }];
  if (mode === 'duel') { B[0].x = -0.9; B[0].vx = 3.4 + R(); B[0].vy = 2.6; B.push({ x: 0.9, y: 0.3, vx: -3.6 - R(), vy: 2.2 + R(), r: 0.26, on: 1, last: -1, col: 1 }); }
  if (mode === 'pattern') { B[0].x = 0; B[0].y = -1.0 - R() * 0.8; const a = 0.55 + R() * 0.7; B[0].vx = Math.cos(a) * sp0; B[0].vy = Math.sin(a) * sp0; }
  if (mode === 'hundred') { B[0].x = 0; B[0].y = 0; }
  const rings = [], bricks = [];
  if (mode === 'escape') for (let i = 0; i < 5; i++) rings.push({ r: 1.25 + i * 0.49, w: (i % 2 ? -1 : 1) * (0.55 + R() * 0.5), a0: R() * 6.283, gap: 0.66, on: 1 });
  if (mode === 'duel') rings.push({ r: 3.2, w: 0.55, a0: R() * 6.283, gap: 0.42, on: 1 });
  if (mode === 'hundred') for (let i = 0; i < 100; i++) rings.push({ r: 0.62 + i * 0.026, w: 0, a0: 0, gap: 0, on: 1 });
  if (mode === 'bricks') for (let l = 0; l < 2; l++) for (let i = 0; i < 24; i++) bricks.push({ l, i, on: 1 });
  const TAIL = 2.6; let stop = dur0;
  for (let k = 0; k <= dur0 * hz; k++) { const t = k * h; if (t > stop) break;
    const frozen = end >= 0 && (mode === 'grow' || mode === 'shrink');
    if (!frozen) for (let bi = 0; bi < B.length; bi++) { const b = B[bi]; if (!b.on) continue;
      b.vy -= g * h; b.x += b.vx * h; b.y += b.vy * h; let d = Math.hypot(b.x, b.y), th = Math.atan2(b.y, b.x), bound = Rin, ring = null, brick = null;
      if (b.out) { if (b.y < -9) b.on = 0; continue; }
      if (mode === 'escape' || mode === 'hundred' || mode === 'duel') { ring = rings.find(q => q.on) || null; bound = ring ? ring.r : 1e9; }
      if (mode === 'bricks') { const i = ((Math.floor(th / (6.2832 / 24)) % 24) + 24) % 24; const b1 = bricks[i], b2 = bricks[24 + i]; if (b1.on) { bound = 2.5; brick = b1; } else if (b2.on) { bound = 2.85; brick = b2; } }
      if (ring && ring.gap > 0) { const gp = ringGap(mode, ring, t), dd = Math.atan2(Math.sin(th - ring.a0 - ring.w * t), Math.cos(th - ring.a0 - ring.w * t));
        if (Math.abs(dd) < gp / 2 - b.r / ring.r * 0.9) { if (d > ring.r + b.r * 0.6) { if (mode === 'duel') { b.out = 1; if (end < 0) { end = t; loser = bi; ev.push([t, -1, b.x, b.y]); } } else { ring.on = 0; order.push(rings.indexOf(ring)); kd++; ev.push([t, -1, b.x, b.y]); if (kd >= rings.length && end < 0) { end = t; b.out = 1; } } } continue; } }
      if (d + b.r > bound) { const nx = b.x / d, ny = b.y / d, vn = b.vx * nx + b.vy * ny; b.x = nx * (bound - b.r); b.y = ny * (bound - b.r);
        if (vn > 0) { b.vx -= 2 * vn * nx; b.vy -= 2 * vn * ny; if (t - b.last > 0.045) { b.last = t; hits++; ev.push([t, hits, b.x + nx * b.r, b.y + ny * b.r]);
            if (mode === 'grow') { b.r = Math.min(b.r + 0.05, Rin - 0.005); if (b.r >= Rin - 0.03 && end < 0) end = t; }
            else if (mode === 'speed') { const s = Math.min(Math.hypot(b.vx, b.vy) * 1.075, 46), s0 = Math.hypot(b.vx, b.vy); b.vx *= s / s0; b.vy *= s / s0; }
            else if (mode === 'multiply') { if (B.length < maxB && t - lastSpawn > 0.052) { lastSpawn = t; const a = R() * 6.283, s = Math.hypot(b.vx, b.vy); B.push({ x: b.x, y: b.y, vx: Math.cos(a) * s, vy: Math.sin(a) * s, r: 0.2, on: 1, last: t, col: B.length }); } }
            else if (mode === 'shrink') { Rin = Math.max(Rin - 0.055, b.r + 0.012); if (Rin <= b.r + 0.02 && end < 0) end = t; }
            else if (mode === 'pattern') { const c = Math.cos(0.047), s = Math.sin(0.047), vx = b.vx * c - b.vy * s; b.vy = b.vx * s + b.vy * c; b.vx = vx; }
            else if (mode === 'bricks' && brick) { brick.on = 0; order.push(bricks.indexOf(brick)); kd++; if (kd >= 48 && end < 0) end = t;
              if (kd >= 34 && kd < 48) { const left = bricks.filter(q => q.on), tg = left[Math.floor(R() * left.length)], ta = (tg.i + 0.5) / 24 * 6.2832, tx = Math.cos(ta) * 2.7 - b.x, ty = Math.sin(ta) * 2.7 - b.y, tl = Math.hypot(tx, ty) || 1, s = Math.hypot(b.vx, b.vy); b.vx = tx / tl * s; b.vy = ty / tl * s + 0.6; } }
            else if (mode === 'hundred' && ring) { ring.on = 0; order.push(rings.indexOf(ring)); kd++; if (kd >= 100 && end < 0) { end = t; b.out = 1; } } }
          const vmin = mode === 'pattern' ? 7.5 : mode === 'hundred' ? 3.0 + kd * 0.10 : mode === 'bricks' ? 9.0 : mode === 'melody' ? 12.0 : mode === 'grow' ? 5.2 : 4.6, s1 = Math.hypot(b.vx, b.vy);
          if (s1 < vmin || mode === 'melody' || mode === 'pattern') { const s2 = (mode === 'melody' || mode === 'pattern') ? vmin : vmin; b.vx *= s2 / s1; b.vy *= s2 / s1; } } } }
    if (mode === 'duel' && B[0].on && B[1].on && !B[0].out && !B[1].out) { const a = B[0], b = B[1], dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy), rr = a.r + b.r; if (d < rr && d > 1e-6) { const nx = dx / d, ny = dy / d, rv = (b.vx - a.vx) * nx + (b.vy - a.vy) * ny, pen = (rr - d) / 2;
        a.x -= nx * pen; a.y -= ny * pen; b.x += nx * pen; b.y += ny * pen; if (rv < 0) { a.vx += rv * nx; a.vy += rv * ny; b.vx -= rv * nx; b.vy -= rv * ny; ev.push([t, -2, (a.x + b.x) / 2, (a.y + b.y) / 2]); } } }
    if (end >= 0 && stop === dur0) stop = Math.min(dur0, end + TAIL);
    if (k % (hz / fr) === 0) { for (let i = 0; i < maxB; i++) { const b = B[i], q = (f * maxB + i) * 3; if (b && b.on) { BX[q] = b.x; BX[q + 1] = b.y; BX[q + 2] = b.r; } else BX[q + 2] = 0; } RI[f] = Rin; CN[f] = hits; KD[f] = kd; f++; } }
  Q.mode = mode; Q.BX = BX; Q.RI = RI; Q.CN = CN; Q.KD = KD; Q.nf = f; Q.fr = fr; Q.maxB = maxB; Q.rings = rings; Q.bricks = bricks; Q.order = order; Q.ev = ev; Q.end = end; Q.loser = loser; Q.nB = B.length;
  Q.dur = Math.max(6, (f - 1) / fr); Q.title = o.title || RING_T[mode][en ? 1 : 0]; Q.vmax = 46; }
function ringBoxes(O, cx, cy, r, th, dep, n, col, a0, gap, z) { const seg = 6.2832 * (r + th / 2) / n; for (let i = 0; i < n; i++) { const a = (i + 0.5) / n * 6.2832; if (gap > 0) { const dd = Math.atan2(Math.sin(a - a0), Math.cos(a - a0)); if (Math.abs(dd) < gap / 2) continue; }
    O.push({ t: 'box', p: [cx + Math.cos(a) * (r + th / 2), cy + Math.sin(a) * (r + th / 2), z || 0], size: [th, seg * 1.04, dep], rot: [0, 0, a], col: typeof col === 'function' ? col(i / n) : col, mat: 'plain', shadow: false }); } }
function ringFrame(Q, t, vert, CO, en) {
  const O = [], sh = [], mode = Q.mode, f = cl(Math.round(t * Q.fr), 0, Q.nf - 1), C = [0, 4.6], Rin = Q.RI[f], kd = Q.KD[f], hits = Q.CN[f], mb = Q.maxB; let hud = '', big = '';
  const gone = new Set(Q.order.slice(0, kd)), BC = ['#ff4a3c', '#3c8cff'], done = Q.end >= 0 && t >= Q.end;
  // сцена: подиум и стойки
  O.push({ t: 'box', p: [0, 0.2, 0], size: [5.6, 0.4, 2.2], col: '#20222e', mat: 'plain', shadow: false }); O.push({ t: 'box', p: [0, 0.44, 0], size: [5.2, 0.08, 1.9], col: '#ffcc33', mat: 'glow', shadow: false });
  for (const sx of [-1, 1]) O.push({ t: 'limb', pts: [[sx * 2.2, 0.4, -0.5], [sx * 2.9, C[1] - 1.9, -0.5]], r0: 0.13, r1: 0.1, col: '#3a3d4e', mat: 'plain' });
  sh.push([0, 0, 3.4, 0.45]);
  if (mode === 'escape' || mode === 'duel') { Q.rings.forEach((q, i) => { if (gone.has(i)) return; const gp = ringGap(mode, q, t); ringBoxes(O, C[0], C[1], q.r, 0.13, 0.5, Math.round(22 + q.r * 14), hue3((i * 0.17 + 0.02) % 1), q.a0 + q.w * t, gp, 0); }); }
  else if (mode === 'hundred') { Q.rings.forEach((q, i) => { if (gone.has(i)) return; ringBoxes(O, C[0], C[1], q.r, 0.018, 0.34, Math.round(12 + q.r * 9), hue3((i * 0.031) % 1), 0, 0, 0); }); }
  else { const pulse = mode === 'melody' ? hue3(((hits * 0.137) % 1)) : null; ringBoxes(O, C[0], C[1], Rin, 0.2, 0.55, 72, pulse || (u => hue3((u + t * 0.03) % 1)), 0, 0, 0); }
  if (mode === 'bricks') Q.bricks.forEach((b, i) => { if (gone.has(i)) return; const a = (b.i + 0.5) / 24 * 6.2832, r0 = b.l ? 2.85 : 2.5, rm = r0 + 0.175;
    O.push({ t: 'box', p: [C[0] + Math.cos(a) * rm, C[1] + Math.sin(a) * rm, 0], size: [0.31, 6.2832 * rm / 24 * 0.9, 0.5], rot: [0, 0, a], col: b.l ? hue3((b.i / 24 + 0.5) % 1) : hue3(b.i / 24), mat: 'plain', shadow: false }); });
  // след и шары
  const tailN = (mode === 'pattern' || mode === 'multiply') ? 0 : 16, stepT = 1;
  if (mode === 'pattern') { const P = [[Q.BX[0], Q.BX[1]]]; for (const e of Q.ev) { if (e[0] > t) break; const d = Math.hypot(e[2], e[3]), k = (d - 0.26) / d; P.push([e[2] * k, e[3] * k]); } P.push([Q.BX[(f * mb) * 3], Q.BX[(f * mb) * 3 + 1]]);
    for (let i = Math.max(0, P.length - 400); i < P.length - 1; i++) { const a = P[i], b = P[i + 1], L = Math.hypot(b[0] - a[0], b[1] - a[1]); if (L < 1e-3) continue;
      O.push({ t: 'box', p: [C[0] + (a[0] + b[0]) / 2, C[1] + (a[1] + b[1]) / 2, -0.05], size: [L, 0.045, 0.045], rot: [0, 0, Math.atan2(b[1] - a[1], b[0] - a[0])], col: hue3((i * 0.047) % 1), mat: 'glow', shadow: false }); } }
  for (let bi = 0; bi < Q.nB && bi < mb; bi++) { const q = (f * mb + bi) * 3, r = Q.BX[q + 2]; if (r <= 0) continue; const x = C[0] + Q.BX[q], y = C[1] + Q.BX[q + 1];
    const col = mode === 'duel' ? BC[bi] : mode === 'multiply' ? hue3((bi * 0.0618) % 1) : mode === 'melody' ? '#ffffff' : mode === 'speed' ? hue3(0.02 + 0.14 * (1 - Math.min(1, hits / 60))) : '#ffd24a';
    if (bi < 2) for (let j = stepT; j <= tailN; j += stepT) { const q2 = ((f - j) * mb + bi) * 3; if (f - j < 0 || Q.BX[q2 + 2] <= 0) break; const k = 1 - j / (tailN + 1);
        O.push({ t: 'ball', p: [C[0] + Q.BX[q2], C[1] + Q.BX[q2 + 1], -0.02], r: mode === 'pattern' ? 0.05 : Q.BX[q2 + 2] * (0.25 + 0.6 * k), col: mode === 'pattern' ? hue3(((f - j) * 0.0016) % 1) : col, mat: mode === 'pattern' ? 'glow' : 'plain', low: true }); }
    O.push({ t: 'ball', p: [x, y, 0], r, col, mat: 'plain', low: mode === 'multiply' }); }
  // искры от ударов
  for (let i = Q.ev.length - 1; i >= 0; i--) { const e = Q.ev[i], dt = t - e[0]; if (dt < 0) continue; if (dt > 0.42) break; if (mode === 'multiply' && i % 4) continue; const RS = rnd3(i * 7 + 1), n = e[1] === -1 ? 14 : 6;
    for (let j = 0; j < n; j++) { const a = RS() * 6.2832, s = (1.5 + RS() * 3.5) * (e[1] === -1 ? 1.8 : 1); O.push({ t: 'ball', p: [C[0] + e[2] + Math.cos(a) * s * dt, C[1] + e[3] + Math.sin(a) * s * dt - 4 * dt * dt, (RS() - 0.5) * 0.8 * dt * 3], r: 0.055 * (1 - dt / 0.42), col: e[1] === -1 ? '#ffffff' : '#ffe9a0', mat: 'glow', low: true }); } }
  const sway = 0.10 * Math.sin(t * 0.45), dist = (vert ? 19.5 : 11.2) / CO.zoom, ya = sway + CO.yaw, look = [C[0], C[1] - (vert ? 0.2 : 0.1), 0], eye = [look[0] + Math.sin(ya) * dist, look[1] + 0.5 + CO.pitch * dist, Math.cos(ya) * dist];
  const T = en ? 1 : 0;
  if (mode === 'grow') { hud = (T ? 'BOUNCES: ' : 'УДАРОВ: ') + hits; if (done) big = T ? 'FULL!' : 'ЗАПОЛНИЛ!'; }
  else if (mode === 'speed') { const q = (f * mb) * 3, q0 = (Math.max(0, f - 1) * mb) * 3, v = Math.hypot(Q.BX[q] - Q.BX[q0], Q.BX[q + 1] - Q.BX[q0 + 1]) * Q.fr; hud = (T ? 'SPEED: ' : 'СКОРОСТЬ: ') + Math.round(v * 10) + (T ? ' km/h' : ' км/ч'); }
  else if (mode === 'multiply') { let c = 0; for (let bi = 0; bi < mb; bi++) if (Q.BX[(f * mb + bi) * 3 + 2] > 0) c++; hud = (T ? 'BALLS: ' : 'ШАРОВ: ') + c; if (c >= mb) big = mb + '!'; }
  else if (mode === 'escape') { hud = (T ? 'RINGS LEFT: ' : 'КОЛЕЦ ОСТАЛОСЬ: ') + (5 - kd); if (done) big = T ? 'FREE!' : 'СВОБОДА!'; else if (t > Q.dur - 1.2 && Q.end < 0) big = T ? 'TRAPPED…' : 'НЕ ВЫБРАЛСЯ…'; }
  else if (mode === 'melody') hud = (T ? 'NOTES: ' : 'НОТ: ') + hits;
  else if (mode === 'shrink') { hud = (T ? 'RING: ' : 'КОЛЬЦО: ') + Math.round(Rin / 3.2 * 100) + '%'; if (done) big = T ? 'STUCK!' : 'ЗАЖАТ!'; }
  else if (mode === 'duel') { if (done) big = Q.loser === 0 ? (T ? 'BLUE WINS!' : 'ПОБЕДИЛ СИНИЙ!') : (T ? 'RED WINS!' : 'ПОБЕДИЛ КРАСНЫЙ!'); else if (t > Q.dur - 1.2) big = T ? 'DRAW' : 'НИЧЬЯ'; else hud = T ? 'WHO FALLS OUT FIRST?' : 'КТО ВЫЛЕТИТ ПЕРВЫМ?'; }
  else if (mode === 'pattern') hud = (T ? 'LINES: ' : 'ЛИНИЙ: ') + hits;
  else if (mode === 'bricks') { hud = (T ? 'BRICKS LEFT: ' : 'КИРПИЧЕЙ ОСТАЛОСЬ: ') + (48 - kd); if (done) big = T ? 'CLEAN!' : 'ЧИСТО!'; }
  else if (mode === 'hundred') { hud = (T ? 'RINGS LEFT: ' : 'КОЛЕЦ ОСТАЛОСЬ: ') + (100 - kd); if (done) big = T ? 'FREE!' : 'СВОБОДА!'; }
  return { O, sh, eye, look, hud, big }; }
// ---------------------------------------------------------------- мини-симуляции библиотеки: домино, падающие шары, сравнение размеров, колесо выбывания
let SIM = null;
const hue3 = h => { const f = n => { const k = (n + h * 12) % 12, c = 0.56 - 0.44 * Math.max(-1, Math.min(k - 3, 9 - k, 1)); return Math.round(c * 255).toString(16).padStart(2, '0'); }; return '#' + f(0) + f(8) + f(4); };
const PLANETS = [['Луна', 'Moon', 3474, '#b9b9c0'], ['Меркурий', 'Mercury', 4879, '#9a8f86'], ['Марс', 'Mars', 6779, '#c8603c'], ['Венера', 'Venus', 12104, '#e0b871'], ['Земля', 'Earth', 12742, '#3f7fd0'], ['Нептун', 'Neptune', 49244, '#3a5fd8'], ['Уран', 'Uranus', 50724, '#7fd6e0'], ['Сатурн', 'Saturn', 116460, '#d9c08a'], ['Юпитер', 'Jupiter', 139820, '#c99a6a'], ['Солнце', 'Sun', 1392700, '#ffcc33']];
const NAMES9 = [['Красный', 'Red', '#e03c3c'], ['Синий', 'Blue', '#3c78e0'], ['Зелёный', 'Green', '#3caa58'], ['Жёлтый', 'Yellow', '#e8c330'], ['Розовый', 'Pink', '#e868b0'], ['Оранжевый', 'Orange', '#f08a2c'], ['Голубой', 'Cyan', '#3cc8d8'], ['Фиолетовый', 'Purple', '#9058e0'], ['Белый', 'White', '#eeeeee'], ['Чёрный', 'Black', '#3a3a44'], ['Лайм', 'Lime', '#a8e040'], ['Бирюзовый', 'Teal', '#2ca89a']];
function simInit(kind, seed, o) {
  o = o || {}; const R = rnd3((seed || 1) * 13 + 5), en = o.lang === 'en'; SIM = { kind, seed, o, en }; OV = document.createElement('canvas'); OV.width = W; OV.height = H; OX = OV.getContext('2d');
  if (kind === 'domino') { const n = cl(o.n || 160, 30, 400), gap = 0.42, P = [], shape = (seed || 0) % 3; let x = 0, z = 0, a = 0, s = 0;
    for (let i = 0; i < n; i++) { const u = i / n; a = shape === 0 ? 1.15 * Math.sin(s * 0.28) : shape === 1 ? s / (2.2 + s * 0.055) : 0.9 * Math.sin(s * 0.5) + s * 0.03; P.push([x, z, a, hue3((u * (2 + seed % 3)) % 1)]); x += Math.sin(a) * gap; z += Math.cos(a) * gap; s += gap; }
    SIM.P = P; SIM.t0 = 2.2; SIM.dt = cl(o.speed || 1, 0.5, 2) > 0 ? 0.085 / cl(o.speed || 1, 0.5, 2) : 0.085; SIM.dur = SIM.t0 + n * SIM.dt + 4.5; SIM.title = o.title || (en ? n + ' DOMINOES' : n + ' КОСТЯШЕК ДОМИНО'); }
  else if (kind === 'balls') { const n = cl(o.n || 90, 10, 160), B = [], dur = cl(o.dur || 28, 12, 60), hz = 120, fr = 60, half = 2.6;
    for (let i = 0; i < n; i++) B.push({ r: 0.26 + R() * 0.26, x: (R() - 0.5) * 3.6, y: 9 + R() * 2, z: (R() - 0.5) * 3.6, vx: (R() - 0.5) * 2, vy: 0, vz: (R() - 0.5) * 2, t: 1.2 + i * (dur - 9) / n, col: hue3(R()), on: 0 });
    const C = new Float32Array(Math.ceil(dur * fr + 2) * n * 3), cnt = new Uint16Array(Math.ceil(dur * fr + 2)); let f = 0;
    for (let k = 0; k <= dur * hz; k++) { const t = k / hz, h = 1 / hz;
      for (const b of B) { if (!b.on) { if (t >= b.t) b.on = 1; else continue; } b.vy -= 14 * h; b.x += b.vx * h; b.y += b.vy * h; b.z += b.vz * h;
        if (b.y < b.r) { b.y = b.r; if (b.vy < 0) b.vy = -b.vy * 0.45; b.vx *= 0.985; b.vz *= 0.985; if (Math.abs(b.vy) < 0.25) b.vy = 0; }
        for (const ax of ['x', 'z']) { const v = ax === 'x' ? 'vx' : 'vz'; if (b[ax] > half - b.r) { b[ax] = half - b.r; b[v] = -Math.abs(b[v]) * 0.5; } if (b[ax] < -half + b.r) { b[ax] = -half + b.r; b[v] = Math.abs(b[v]) * 0.5; } } }
      for (let it = 0; it < 2; it++) for (let i = 0; i < n; i++) { const a = B[i]; if (!a.on) continue; for (let j = i + 1; j < n; j++) { const b = B[j]; if (!b.on) continue; const dx = b.x - a.x, dy = b.y - a.y, dz = b.z - a.z, rr = a.r + b.r, d2 = dx * dx + dy * dy + dz * dz; if (d2 >= rr * rr || d2 < 1e-9) continue;
        const d = Math.sqrt(d2), nx = dx / d, ny = dy / d, nz = dz / d, ma = a.r * a.r * a.r, mb = b.r * b.r * b.r, pen = (rr - d) * 0.5, ka = mb / (ma + mb), kb = ma / (ma + mb);
        a.x -= nx * pen * 2 * ka; a.y -= ny * pen * 2 * ka; a.z -= nz * pen * 2 * ka; b.x += nx * pen * 2 * kb; b.y += ny * pen * 2 * kb; b.z += nz * pen * 2 * kb;
        const rv = (b.vx - a.vx) * nx + (b.vy - a.vy) * ny + (b.vz - a.vz) * nz; if (rv < 0) { const jn = -(1.3) * rv; a.vx -= jn * ka * nx; a.vy -= jn * ka * ny; a.vz -= jn * ka * nz; b.vx += jn * kb * nx; b.vy += jn * kb * ny; b.vz += jn * kb * nz; } } }
      if (k % (hz / fr) === 0) { let c = 0; for (let i = 0; i < n; i++) { const b = B[i], q = (f * n + i) * 3; C[q] = b.x; C[q + 1] = b.on ? Math.max(b.r, b.y) : 99; C[q + 2] = b.z; c += b.on; } cnt[f] = c; f++; } }
    SIM.B = B; SIM.C = C; SIM.cnt = cnt; SIM.nf = f; SIM.fr = fr; SIM.half = half; SIM.dur = dur; SIM.title = o.title || (en ? n + ' BALLS' : n + ' ШАРОВ В КОРОБКЕ'); }
  else if (kind === 'size') { const L = PLANETS.map(p => ({ name: en ? p[1] : p[0], d: p[2], r: p[2] / 2000, col: p[3] })); let x = 0; L.forEach((p, i) => { if (i) x += L[i - 1].r + p.r * 1.25; p.x = x; });
    SIM.L = L; SIM.seg = cl(o.seg || 3.2, 2, 6); SIM.dur = 2 + SIM.seg * L.length + 2.5; SIM.title = o.title || (en ? 'SIZE COMPARISON' : 'СРАВНЕНИЕ РАЗМЕРОВ'); }
  else if (kind === 'wheel') { const n = cl(o.n || 8, 3, 12), nm = (o.names && o.names.length >= 3 ? o.names.slice(0, 12).map((s, i) => [s, s, NAMES9[i % 12][2]]) : NAMES9.slice(0, n)), m = nm.length, roles = ['boy', 'girl', 'man', 'woman', 'student', 'athlete'];
    const Pp = nm.map((q, i) => ({ name: en ? q[1] : q[0], col: q[2], a: i / m * 6.2832, role: roles[i % roles.length], out: 1e9 })), alive = Pp.map((_, i) => i), rounds = []; let ang = 0, t = 2.6;
    while (alive.length > 1) { const v = alive.splice(Math.floor(R() * alive.length), 1)[0], turns = 2 + Math.floor(R() * 2); let a1 = Pp[v].a + 6.2832 * turns; while (a1 < ang + 6.2832 * 2) a1 += 6.2832; rounds.push({ t0: t, t1: t + 3.3, a0: ang, a1, v }); Pp[v].out = t + 3.3; ang = a1; t += 4.5; }
    SIM.Pp = Pp; SIM.rounds = rounds; SIM.win = alive[0]; SIM.tEnd = t; SIM.dur = t + 4; SIM.title = o.title || (en ? 'WHO IS OUT?' : 'КТО ВЫЛЕТИТ?'); }
  else if (kind === 'ring') ringInit(SIM, seed || 1, o);
  else if (window.G3 && window.G3[kind]) window.G3[kind].init(SIM, seed || 1, o);      // игры из toonfilm3d/games*.js
  else return 0;
  return SIM.dur; }
function simFrame(t) {
  const Q = SIM, O = [], sh = [], labels = [], CO = window.CAMO || { yaw: 0, zoom: 1, pitch: 0 }, vert = H > W, en = Q.en; let eye, look, fov = 40, sky = 'day', ground = 'floor', hud = '', big = '', amb = null;
  if (Q.kind === 'domino') { const P = Q.P, n = P.length, h = 1.0, w = 0.5, d = 0.12, fi = cl((t - Q.t0) / Q.dt, 0, n - 1), i0 = Math.floor(fi); let fallen = 0;
    for (let i = 0; i < n; i++) { const p = P[i], u = cl((t - Q.t0 - i * Q.dt) / 0.34, 0, 1), th = (i === n - 1 ? 1.5 : 1.25) * u * u, f = [Math.sin(p[2]), Math.cos(p[2])]; if (u >= 1) fallen++;
      const px = p[0] + f[0] * d / 2, pz = p[1] + f[1] * d / 2, cx = px + f[0] * (Math.sin(th) * h / 2 - Math.cos(th) * d / 2), cy = Math.cos(th) * h / 2 + Math.sin(th) * d / 2, cz = pz + f[1] * (Math.sin(th) * h / 2 - Math.cos(th) * d / 2);
      O.push({ t: 'box', p: [cx, cy, cz], size: [w, h, d], rot: [p[2], th, 0], col: p[3], mat: 'plain', shadow: false }); if (i % 3 === 0) sh.push([p[0], p[1], 0.4, 0.3]); }
    const c = P[i0], c2 = P[Math.min(n - 1, i0 + 1)], k = fi - i0, fx = c[0] + (c2[0] - c[0]) * k, fz = c[1] + (c2[1] - c[1]) * k, end = cl((t - Q.t0 - n * Q.dt - 0.6) / 2.5, 0, 1), e2 = sm(end);
    let mx = 0, mz = 0, rad = 0; for (const p of P) { mx += p[0] / n; mz += p[1] / n; } for (const p of P) rad = Math.max(rad, Math.hypot(p[0] - mx, p[1] - mz));
    const axis = Math.atan2(P[n - 1][0] - P[0][0], P[n - 1][1] - P[0][1]) + (vert ? Math.PI : Math.PI / 2), ya0 = c[2] + 2.5 + 0.25 * Math.sin(t * 0.3), ya = ya0 + (axis + 0.12 * Math.sin(t * 0.5) - ya0) * e2 + CO.yaw;
    if (!Q.dEnd) { let d = rad * 1.1 + 3; for (let it = 0; it < 30; it++, d *= 1.1) { const le = [mx, 0.4, mz], ee = [mx + Math.sin(axis) * d * 0.65, d * 1.05, mz + Math.cos(axis) * d * 0.65], VPf = M.mul(M.persp(40 * Math.PI / 180, W / H, 0.05, 500), M.look(ee, le, [0, 1, 0])); let ok = true;
        for (const p of P) { const q = proj3(VPf, [p[0], 0.2, p[1]]); if (!q || q[0] < W * 0.07 || q[0] > W * 0.93 || q[1] < H * 0.17 || q[1] > H * 0.95) { ok = false; break; } } if (ok) break; } Q.dEnd = d; }
    const dEnd = Q.dEnd, dist = ((vert ? 7.5 : 6) * (1 - e2) + dEnd * e2) / CO.zoom; look = [fx + (mx - fx) * e2, 0.4, fz + (mz - fz) * e2];
    eye = [look[0] + Math.sin(ya) * dist * (1 - 0.35 * e2), (3.4 + CO.pitch * 8) * (1 - e2) + dEnd * 1.05 * e2, look[2] + Math.cos(ya) * dist * (1 - 0.35 * e2)]; hud = (en ? 'FALLEN: ' : 'УПАЛО: ') + fallen + ' / ' + n; if (end >= 1) big = en ? 'PERFECT!' : 'ИДЕАЛЬНО!'; }
  else if (Q.kind === 'balls') { const n = Q.B.length, f = cl(Math.round(t * Q.fr), 0, Q.nf - 1), hf = Q.half, wc = '#4a5068';
    for (let i = 0; i < n; i++) { const q = (f * n + i) * 3, y = Q.C[q + 1]; if (y > 50) continue; O.push({ t: 'ball', p: [Q.C[q], y, Q.C[q + 2]], r: Q.B[i].r, col: Q.B[i].col, mat: 'plain' }); if (y < 1.2) sh.push([Q.C[q], Q.C[q + 2], Q.B[i].r, 0.35]); }
    for (const s of [-1, 1]) { O.push({ t: 'box', p: [s * (hf + 0.1), 0.35, 0], size: [0.2, 0.7, hf * 2 + 0.4], col: wc, mat: 'plain', shadow: false }); O.push({ t: 'box', p: [0, 0.35, s * (hf + 0.1)], size: [hf * 2 + 0.4, 0.7, 0.2], col: wc, mat: 'plain', shadow: false }); }
    const ya = 0.5 + t * 0.12 + CO.yaw, dist = (vert ? 15 : 11) / CO.zoom; look = [0, 1.6, 0]; eye = [Math.sin(ya) * dist, 5.2 + CO.pitch * dist, Math.cos(ya) * dist]; hud = (en ? 'BALLS: ' : 'ШАРОВ: ') + Q.cnt[f]; }
  else if (Q.kind === 'size') { const L = Q.L, u = cl((t - 1.2) / Q.seg, 0, L.length - 1), i0 = Math.floor(u), i1 = Math.min(L.length - 1, i0 + 1), k = sm(cl((u - i0) * 1.6 - 0.3, 0, 1)), rf = Math.exp(Math.log(L[i0].r) * (1 - k) + Math.log(L[i1].r) * k), s = 1 / rf, xf = L[i0].x + (L[i1].x - L[i0].x) * k;
    sky = 'space'; ground = null; amb = [0.8, 0.8, 0.86];
    { const RS = rnd3(77); for (let j = 0; j < 90; j++) O.push({ t: 'ball', p: [(RS() - 0.5) * 60, (RS() - 0.3) * 50, -28 - RS() * 12], r: 0.04 + RS() * 0.07, col: '#ffffff', mat: 'glow' }); }
    L.forEach((p, i) => { const r = p.r * s, x = (p.x - xf) * s; if (r < 0.01 || x - r > 60 || x + r < -40) return; const sun = i === L.length - 1; O.push({ t: 'ball', p: [x, r, 0], r, col: p.col, mat: sun ? 'glow' : 'plain' });
      if (p.name === 'Сатурн' || p.name === 'Saturn') O.push({ t: 'ball', p: [x, r, 0], r: [r * 1.9, r * 0.012, r * 1.9], col: '#cbb88a', mat: 'plain' });
      if (r > 0.3 && r < 14) labels.push([[x, r * 2 + 0.18, 0], p.name, String(p.d).replace(/\B(?=(\d{3})+(?!\d))/g, ' ') + (en ? ' km' : ' км'), cl((r - 0.3) / 0.3, 0, 1) * cl((14 - r) / 6, 0, 1) * cl((t - 2.1) / 0.4, 0, 1)]); });
    const ya = 0.12 + 0.07 * Math.sin(t * 0.45) + CO.yaw, dist = (vert ? 7.6 : 6.5) * (1 + 0.02 * Math.sin(t * 0.31)) / CO.zoom; look = [vert ? 0.2 : 0.6, 1.05, 0]; eye = [look[0] + Math.sin(ya) * dist, 1.5 + CO.pitch * dist, Math.cos(ya) * dist]; }
  else if (Q.kind === 'ring') { const r = ringFrame(Q, t, vert, CO, en); for (const q of r.O) O.push(q); for (const q of r.sh) sh.push(q); eye = r.eye; look = r.look; hud = r.hud; big = r.big; sky = 'night'; ground = 'stone'; amb = [0.85, 0.85, 0.95]; }
  else if (window.G3 && window.G3[Q.kind]) { const r = window.G3[Q.kind].frame(Q, t, vert, CO, en); for (const q of r.O) O.push(q); for (const q of (r.sh || [])) sh.push(q); for (const q of (r.labels || [])) labels.push(q); eye = r.eye; look = r.look; hud = r.hud || ''; big = r.big || ''; sky = r.sky || 'night'; ground = r.ground === undefined ? 'stone' : r.ground; amb = r.amb || [0.85, 0.85, 0.95]; if (r.fov) fov = r.fov; }
  else if (Q.kind === 'wheel') { const Pp = Q.Pp, rad = 3.3; let ang = 0, cur = null; for (const r of Q.rounds) { if (t >= r.t0) { const k = cl((t - r.t0) / (r.t1 - r.t0), 0, 1); ang = r.a0 + (r.a1 - r.a0) * (1 - Math.pow(1 - k, 3)); cur = r; } }
    sky = 'night'; amb = [0.8, 0.8, 0.92]; let left = 0;
    Pp.forEach((p, i) => { const dt = t - p.out, x = Math.sin(p.a) * rad, z = Math.cos(p.a) * rad; if (dt > 1.6) return; if (dt < 0) left++; const win = i === Q.win && t > Q.tEnd - 0.4, o = [];
      const c = { x3: x, z3: z, dir3: win ? p.a + 0.25 : p.a + Math.PI, act3: dt > 0 ? 'fall' : win ? 'cheer' : (cur && cur.v === i && t > cur.t1 - 1.0 ? 'scared' : 'idle'), moving: false, expr: dt > 0 ? 'sad' : win ? 'happy' : (cur && cur.v === i && t > cur.t1 - 1.0 ? 'scared' : 'neutral') };
      const inf = human3(o, { role: p.role, seed: i, over: { tc: p.col } }, c, dt > 0 ? dt : t + i, 0, 'plain'); if (dt > 0.9) xform3(o, [x, 0, z], 1, -(dt - 0.9) * 3); for (const q of o) O.push(q);
      if (dt < 0.9) { sh.push([x, z, 0.5, 0.5]); labels.push([[x, 2.05, z], p.name, '', 1, p.col]); }
      O.push({ t: 'ball', p: [x, 0.02, z], r: [0.75, 0.03, 0.75], col: dt > 0 ? '#3a3a44' : p.col, mat: 'plain' }); });
    O.push({ t: 'ball', p: [0, 0.05, 0], r: [1.1, 0.08, 1.1], col: '#2a2c3a', mat: 'plain' }); O.push({ t: 'limb', pts: [[0, 0, 0], [0, 1.0, 0]], r0: 0.14, r1: 0.14, col: '#c9ccd4', mat: 'plain' });
    const ax = Math.sin(ang), az = Math.cos(ang); O.push({ t: 'limb', pts: [[-ax * 0.5, 1.05, -az * 0.5], [ax * 2.1, 1.05, az * 2.1]], r0: 0.1, r1: 0.1, col: '#ffcc33', mat: 'glow' }); O.push({ t: 'limb', pts: [[ax * 2.1, 1.05, az * 2.1], [ax * 2.75, 1.05, az * 2.75]], r0: 0.26, r1: 0.02, col: '#ff4a3c', mat: 'glow' }); O.push({ t: 'ball', p: [0, 1.1, 0], r: 0.24, col: '#ffcc33', mat: 'plain' });
    const wk = sm(cl((t - Q.tEnd + 0.2) / 1.5, 0, 1)), wp = Pp[Q.win], ya = 0.4 + t * 0.07 + CO.yaw, dist = ((vert ? 19 : 11.5) * (1 - wk) + (vert ? 7 : 5) * wk) / CO.zoom; look = [Math.sin(wp.a) * rad * wk, 1.0 + 0.2 * wk, Math.cos(wp.a) * rad * wk];
    const yw = ya * (1 - wk) + (wp.a + 0.25) * wk; eye = [look[0] + Math.sin(yw) * dist, (vert ? 9 : 5.6) * (1 - wk) + 1.8 * wk + CO.pitch * dist, look[2] + Math.cos(yw) * dist]; hud = t > Q.tEnd ? '' : (en ? 'LEFT: ' : 'ОСТАЛОСЬ: ') + left; if (t > Q.tEnd + 0.3) big = (en ? 'WINNER: ' : 'ПОБЕДИТЕЛЬ: ') + wp.name.toUpperCase(); }
  const S = { t, cam: { e: eye, c: look, fov }, sky, objs: (ground ? [{ t: 'ground', kind: ground, size: 70 }] : []).concat(O), shadowsAt: sh, fogEnd: 400, q: 0.5, sun: [-0.45, 0.85, 0.55] }; if (amb) { S.ambient = amb; S.sunK = 0.6; }
  renderScene(S);
  const X = OX; X.setTransform(1, 0, 0, 1, 0, 0); X.drawImage(cv, 0, 0); X.textAlign = 'center'; X.textBaseline = 'middle';
  const VP = M.mul(M.persp(fov * Math.PI / 180, W / H, 0.05, 500), M.look(eye, look, [0, 1, 0])), fs = Math.round(Math.min(W, H) * 0.062), F = px => '900 ' + px + 'px "Segoe UI","Arial Black",Arial,sans-serif';
  const stroke = (txt, x, y, px, col) => { X.font = F(px); X.lineJoin = 'round'; X.lineWidth = px * 0.22; X.strokeStyle = '#0c0c12'; X.strokeText(txt, x, y); X.fillStyle = col; X.fillText(txt, x, y); };
  for (const [p, a, b, al, col, sc] of labels) { const q = proj3(VP, p); if (!q || q[0] < -W * 0.2 || q[0] > W * 1.2) continue; const fz = fs * 0.62 * (sc || 1); X.globalAlpha = al; X.font = F(fz); const hw = X.measureText(a.toUpperCase()).width / 2 + fs * 0.15, lx = (Q.kind === 'wheel' || (window.G3 && window.G3[Q.kind])) ? cl(q[0], hw, W - hw) : q[0]; stroke(a.toUpperCase(), lx, q[1] - (b ? fs * 0.55 : 0), fz, col || '#ffffff'); if (b) stroke(b, lx, q[1] + fs * 0.12, fs * 0.5, '#ffd24a'); X.globalAlpha = 1; }
  if (hud) stroke(hud, W * 0.5, H * 0.1, fs * 0.7, '#ffd24a');
  if (Q.title && t < 2.2) { X.globalAlpha = cl(Math.min(t / 0.3, (2.2 - t) / 0.4), 0, 1); const ws = Q.title.toUpperCase().split(' '), ls = []; let cur = ''; for (const w of ws) { if ((cur + ' ' + w).length > (vert ? 14 : 26) && cur) { ls.push(cur); cur = w; } else cur = cur ? cur + ' ' + w : w; } ls.push(cur); ls.forEach((ln, j) => stroke(ln, W / 2, H * 0.22 + j * fs * 1.3, fs * 1.05, '#ffffff')); X.globalAlpha = 1; }
  if (big) stroke(big, W / 2, H * (vert ? 0.2 : 0.16), fs * 0.95, '#ffd24a');
  if (Q.dur - t < 0.5) { X.fillStyle = 'rgba(0,0,0,' + cl(1 - (Q.dur - t) / 0.5, 0, 1) + ')'; X.fillRect(0, 0, W, H); }
  return OV.toDataURL('image/jpeg', 0.92); }
window.simInit = simInit; window.simFrame = simFrame; window.simEvents = () => (SIM && SIM.ev) ? SIM.ev.map(e => [e[0], e[1]]) : []; window.simInfo = () => SIM ? { dur: SIM.dur, end: SIM.end === undefined ? -1 : SIM.end, mode: SIM.mode || '', events: SIM.ev ? SIM.ev.length : 0 } : null;
window.initPlan = initPlan; window.frame = frame; window.setS3 = s => { PLAN3.s3 = s; S3D = {}; };
})();
