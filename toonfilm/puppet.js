// NBS TOON ENGINE · персонажи: скелет, одежда, лица, 60+ действий. Позы — формулы от времени (детерминированно).
const SKIN = ['#f6cfa6', '#eebd8e', '#d9a172', '#b97a4e', '#8a5636', '#fbe0c4'];
const S_ = Math.sin, C_ = Math.cos, pulse = (t, per, w) => { const k = (t % per) / per; return k < w ? S_(k / w * Math.PI) : 0; };
// углы рук [плечо, локоть] в градусах: 0 — вниз, 90 — вперёд (по взгляду), 180 — вверх. ноги — смещение стопы [x, подъём].
const ACT = {
  idle: t => ({ dy: S_(t * 2) * 1.2, la: [-7 + S_(t * 1.3) * 2, 10], ra: [9 - S_(t * 1.3) * 2, 10] }),
  talk: t => ({ dy: S_(t * 2) * 1.2, ra: [28 + 22 * Math.abs(S_(t * 2.6)), 75 + 25 * S_(t * 3.7)], la: [-8, 14 + 10 * S_(t * 2.1)], head: S_(t * 2.3) * 0.05 }),
  listen: t => ({ dy: S_(t * 2) * 1.2, head: 0.05 + S_(t * 1.1) * 0.03, la: [-7, 10], ra: [10, 14] }),
  nod: t => ({ head: 0.1 * Math.abs(S_(t * 5)), dy: S_(t * 2) }),
  no: t => ({ head: 0, flip: S_(t * 7) > 0.6 ? 1 : 0, ra: [20, 60], la: [-20, -60] }),
  walk: (t, w) => { const p = w * 6.4; return { dy: -Math.abs(S_(p)) * 4, lean: 0.05, fr: [S_(p) * 26, Math.max(0, C_(p)) * 15], fl: [-S_(p) * 26, Math.max(0, -C_(p)) * 15], ra: [-S_(p) * 30, 16], la: [S_(p) * 30, 16] }; },
  run: (t, w) => { const p = w * 8; return { dy: -Math.abs(S_(p)) * 9, lean: 0.2, fr: [S_(p) * 42, Math.max(0, C_(p)) * 30], fl: [-S_(p) * 42, Math.max(0, -C_(p)) * 30], ra: [-S_(p) * 55 + 10, 85], la: [S_(p) * 55 + 10, 85] }; },
  sneak: (t, w) => { const p = w * 5; return { dy: 16, lean: 0.28, fr: [S_(p) * 18, Math.max(0, C_(p)) * 22], fl: [-S_(p) * 18, Math.max(0, -C_(p)) * 22], ra: [45, 80], la: [35, 85] }; },
  march: (t, w) => { const p = w * 6.4; return { fr: [S_(p) * 22, Math.max(0, C_(p)) * 30], fl: [-S_(p) * 22, Math.max(0, -C_(p)) * 30], ra: [-S_(p) * 50, 5], la: [S_(p) * 50, 5] }; },
  wave: t => ({ ra: [150 + S_(t * 9) * 18, 18], dy: S_(t * 2) }),
  point: t => ({ ra: [86 + S_(t * 3) * 3, 2], lean: 0.05 }),
  pointup: t => ({ ra: [168, 4], head: -0.08 }),
  cheer: t => { const j = Math.abs(S_(t * 6)) * 22; return { dy: -j, fl: [0, j], fr: [0, j], ra: [160 + S_(t * 12) * 10, 10], la: [-160 - S_(t * 12) * 10, -10] }; },
  clap: t => ({ ra: [48 + S_(t * 14) * 9, 72], la: [38 - S_(t * 14) * 9, 78], dy: S_(t * 7) }),
  think: t => ({ ra: [38, 132], la: [20, 80], head: 0.1 + S_(t * 1.2) * 0.03 }),
  shrug: t => ({ ra: [32, 112], la: [-32, -112], dy: -3 * Math.abs(S_(t * 3)) }),
  facepalm: t => ({ ra: [58, 126], head: 0.18 }),
  cry: t => ({ ra: [66, 122], la: [52, 126], head: 0.16, dx: S_(t * 18) * 1.5, dy: 4 }),
  laugh: t => ({ lean: -0.12, dy: -Math.abs(S_(t * 10)) * 4, ra: [26, 82], la: [16, 86], head: -0.08 }),
  angry: t => ({ lean: 0.1, ra: [142 + S_(t * 13) * 12, 34], la: [-22, -30], fr: [6, pulse(t, 0.7, 0.4) * 16] }),
  scared: t => ({ lean: -0.14, dy: 7, dx: S_(t * 40) * 2, ra: [118, 62], la: [108, 72] }),
  shiver: t => ({ dx: S_(t * 44) * 2, dy: 5, ra: [30, 104], la: [22, 108] }),
  sit: t => ({ dy: 54, fr: [42, 0], fl: [34, 0], ra: [34, 24], la: [28, 26], lean: -0.04 }),
  kneel: t => ({ dy: 52, fr: [-34, 0], fl: [-26, 0], lean: 0.1, ra: [20, 20], la: [14, 22] }),
  pray: t => ({ dy: 52, fr: [-34, 0], fl: [-26, 0], lean: 0.12, ra: [72, 62 + S_(t * 2) * 4], la: [62, 66 + S_(t * 2) * 4], head: -0.1 }),
  beg: t => ({ dy: 52, fr: [-34, 0], fl: [-26, 0], lean: 0.2, ra: [84 + S_(t * 6) * 6, 30], la: [76 - S_(t * 6) * 6, 34], head: -0.14 }),
  bow: t => ({ lean: 0.72 * (0.6 + 0.4 * Math.abs(S_(t * 1.6))), ra: [12, 4], la: [6, 4] }),
  sleep: t => ({ rot: -1.5708, ra: [20, 10], la: [10, 10], dy: S_(t * 1.6) * 1.5 }),
  dead: t => ({ rot: -1.5708, ra: [150, 0], la: [40, 0] }),
  fall: t => { const k = eOut(seg(t, 0, 0.45)), b = t > 0.45 ? Math.abs(S_((t - 0.45) * 9)) * Math.exp(-(t - 0.45) * 5) * 14 : 0; return { rot: -1.5708 * k, dy: -b, ra: [150 * k, 0], la: [60 * k, 0] }; },
  faint: t => ACT.fall(t),
  jump: t => { const j = Math.abs(S_(t * 5.2)) * 44; return { dy: -j, fl: [-4, j * 1.1], fr: [4, j * 1.1], ra: [140, 20], la: [-140, -20] }; },
  dance: t => ({ dx: S_(t * 6) * 9, dy: -Math.abs(S_(t * 6)) * 6, lean: S_(t * 6) * 0.1, ra: [120 + S_(t * 6) * 50, 40], la: [-120 + S_(t * 6) * 50, -40], fr: [S_(t * 6) * 10, pulse(t, 0.52, 0.5) * 10], fl: [S_(t * 6) * 10, pulse(t + 0.26, 0.52, 0.5) * 10] }),
  punch: t => { const e = pulse(t, 0.55, 0.45); return { lean: 0.14 * e, dx: 8 * e, ra: [86, 110 * (1 - e)], la: [40, 110], fr: [10 + 10 * e, 0], fl: [-10, 0] }; },
  kick: t => { const e = pulse(t, 0.8, 0.5); return { lean: -0.16 * e, fr: [52 * e, 46 * e], ra: [-30, 40], la: [50, 60] }; },
  hit: t => { const e = (t % 0.8) / 0.8, a = e < 0.5 ? lerp(60, 172, eOut(e / 0.5)) : lerp(172, 48, eIn((e - 0.5) / 0.3 > 1 ? 1 : (e - 0.5) / 0.3)); return { ra: [a, 22], lean: (a - 110) * -0.0016, la: [20, 40] }; },
  shoot: t => ({ la: [88, 2], ra: [84, 150 - pulse(t, 1.4, 0.2) * 100], lean: -0.04 }),
  aim: t => ({ ra: [88, 3], la: [84, 20], lean: 0.03 }),
  throw: t => { const e = (t % 1.2) / 1.2, a = e < 0.4 ? lerp(40, -60, e / 0.4) : e < 0.6 ? lerp(-60, 130, (e - 0.4) / 0.2) : lerp(130, 40, (e - 0.6) / 0.4); return { ra: [a + 60, 20], lean: (a) * 0.0012 }; },
  carry: t => ({ ra: [52, 62], la: [42, 66], lean: -0.05 }),
  push: (t, w) => Object.assign(ACT.walk(t, w), { lean: 0.32, ra: [84, 4], la: [78, 6] }),
  pull: (t, w) => Object.assign(ACT.walk(t, w), { lean: -0.26, ra: [72, 4], la: [66, 6] }),
  dig: t => { const e = S_(t * 5); return { lean: 0.34 + e * 0.08, ra: [42 + e * 16, 12], la: [34 + e * 16, 30], fr: [12, 0], fl: [-10, 0] }; },
  type: t => ({ ra: [44, 76 + S_(t * 22) * 5], la: [38, 80 - S_(t * 22) * 5], head: 0.08 }),
  write: t => ({ ra: [46 + S_(t * 9) * 3, 78 + S_(t * 13) * 5], la: [30, 70], head: 0.12 }),
  read: t => ({ ra: [42, 96], la: [34, 100], head: 0.14 }),
  phone: t => ({ ra: [34, 142], la: [-8, 12], head: 0.04 + S_(t * 2) * 0.02 }),
  selfie: t => ({ ra: [110, 20], head: -0.05 }),
  eat: t => ({ ra: [44, 98 + 36 * pulse(t, 0.9, 0.6)], la: [30, 60], head: 0.06 }),
  drink: t => { const e = pulse(t, 1.6, 0.6); return { ra: [44, 100 + 34 * e], head: -0.16 * e, la: [-8, 12] }; },
  cook: t => ({ ra: [56 + S_(t * 6) * 8, 40 + C_(t * 6) * 10], la: [40, 50] }),
  drive: t => ({ dy: 54, fr: [42, 0], fl: [34, 0], ra: [70 + S_(t * 3) * 4, 22], la: [62 - S_(t * 3) * 4, 26] }),
  ride: t => ({ dy: 30 + Math.abs(S_(t * 9)) * 5, fr: [22, 0], fl: [16, 0], ra: [60, 30], la: [54, 34], lean: 0.06 }),
  swim: t => ({ rot: 1.25, dy: S_(t * 3) * 4, ra: [170 + S_(t * 7) * 80, 10], la: [170 - S_(t * 7) * 80, 10], fr: [S_(t * 12) * 12, 4], fl: [-S_(t * 12) * 12, 4] }),
  climb: t => ({ ra: [165 + S_(t * 6) * 18, 30], la: [165 - S_(t * 6) * 18, 30], fr: [8, pulse(t, 1.05, 0.5) * 30], fl: [-2, pulse(t + 0.52, 1.05, 0.5) * 30] }),
  hug: t => ({ lean: 0.1, ra: [82, 44], la: [72, 48] }),
  handshake: t => ({ ra: [72 + S_(t * 10) * 6, 14], lean: 0.06 }),
  give: t => ({ ra: [82, 10], lean: 0.08, la: [-8, 12] }),
  salute: t => ({ ra: [70, 142], la: [-4, 4] }),
  hips: t => ({ ra: [46, -98], la: [-46, 98], dy: S_(t * 2) }),
  crossed: t => ({ ra: [30, 102], la: [22, 106], lean: -0.03 }),
  look: t => ({ flip: S_(t * 2.4) > 0 ? 1 : 0, ra: [72, 130], head: 0.02 }),
  sing: t => ({ ra: [58, 96], la: [-30 + S_(t * 3) * 14, -20], head: -0.1, dy: S_(t * 4) * 2 }),
  play: t => ({ ra: [36, 72 + S_(t * 12) * 9], la: [72, 34 + S_(t * 3) * 6], head: 0.06, dy: S_(t * 3) * 1.5 }),
  fish: t => ({ ra: [76 + S_(t * 1.5) * 4, 12], la: [50, 40] }),
  harvest: t => { const e = Math.abs(S_(t * 2.6)); return { lean: 0.3 + 0.4 * e, ra: [30 + 20 * e, 10], la: [22 + 20 * e, 14] }; },
  fly: t => ({ rot: 1.15, dy: -150 + S_(t * 2.5) * 10, ra: [172, 4], la: [20, 6], fr: [0, 0], fl: [0, 0], air: 1 }),
  float: t => ({ dy: -26 + S_(t * 2.2) * 8, ra: [30, 30], la: [-30, -30], air: 1 }),
  cough: t => { const e = pulse(t, 0.9, 0.3); return { lean: 0.22 * e, ra: [50, 118], dy: 3 * e }; },
  stagger: (t, w) => Object.assign(ACT.walk(t, w * 0.6), { lean: 0.22 + S_(t * 3) * 0.1, ra: [30, 40], la: [50, 20] }),
  guard: t => ({ ra: [20, 8], la: [-6, 8], dy: S_(t * 1.5) }),
  hide: t => ({ dy: 46, lean: 0.3, fr: [-20, 0], fl: [-30, 0], ra: [100, 70], la: [90, 80] }),
  stretch: t => ({ ra: [170, 6], la: [-170, -6], lean: -0.08, dy: -4 }),
  hurt: t => ({ lean: 0.3, ra: [40, 100], la: [34, 104], dy: 8, dx: S_(t * 30) * 1.2 }),
  win: t => ACT.cheer(t),
};
const MOVE_ACTS = { walk: 1.25, run: 3.4, sneak: 0.7, march: 1.2, push: 0.8, pull: 0.8, stagger: 0.6 };
const EX = { neutral: { e: 'open', m: 'smile' }, happy: { e: 'happy', m: 'grin' }, sad: { e: 'open', b: -1, m: 'frown', look: [0, 0.5] }, angry: { e: 'open', b: 1, m: 'teeth' }, scared: { e: 'wide', b: -0.6, m: 'o', sweat: 1 }, surprised: { e: 'wide', m: 'o' },
  laugh: { e: 'happy', m: 'open', mm: 0.9 }, cry: { e: 'closed', b: -1, m: 'frown', tears: 1 }, sleep: { e: 'closed', m: 'o', mm: 0.25 }, dead: { e: 'x', m: 'flat' }, smug: { e: 'half', b: 0.5, m: 'smirk' }, love: { e: 'heart', m: 'grin', blush: 1 },
  think: { e: 'open', look: [0.4, -0.7], m: 'flat' }, sick: { e: 'half', m: 'wavy', b: -0.5 }, shy: { e: 'open', look: [0, 0.6], m: 'smile', blush: 1 }, tired: { e: 'half', m: 'flat' }, pain: { e: 'squint', m: 'teeth', b: -0.4 }, evil: { e: 'open', b: 1, m: 'grin' }, proud: { e: 'happy', m: 'smirk', b: 0.3 } };
// ---------------------------------------------------------------- роли (пресеты внешности). top: shirt|suit|robe|dress|armor|coat|tunic
const ROLE = {
  man: { top: 'shirt', hair: 'short' }, woman: { top: 'dress', hair: 'long', fem: 1 }, boy: { top: 'shirt', hair: 'spiky', h: 0.66, hs: 1.22 }, girl: { top: 'dress', hair: 'pig', h: 0.64, hs: 1.22, fem: 1 },
  baby: { top: 'shirt', hair: 'bald', h: 0.42, hs: 1.5, tc: '#bfe3ff' }, oldman: { top: 'coat', hair: 'side', hairc: '#e4e0ec', beard: 'long', tc: '#7a6a5a', glasses: 0 }, oldwoman: { top: 'dress', hat: 'scarf', hc: '#f0ece2', hairc: '#e4e0ec', tc: '#6a5a8a', fem: 1 },
  king: { top: 'robe', tc: '#8e2438', cape: '#c9a12e', hat: 'crown', beard: 'short', belt: '#ffd24a' }, queen: { top: 'robe', tc: '#6a2c8e', hat: 'crown', hair: 'long', fem: 1, belt: '#ffd24a' }, prince: { top: 'tunic', tc: '#2f5fae', hat: 'crown', cape: '#b5303c' }, princess: { top: 'dress', tc: '#ff8fc0', hat: 'crown', hair: 'long', fem: 1 },
  khan: { top: 'robe', tc: '#1f4f8e', cape: '#8e2438', hat: 'borik', hc: '#c9a12e', beard: 'short', belt: '#ffd24a', must: 1 }, batyr: { top: 'armor', tc: '#8f97a6', pc: '#5a4030', hat: 'helmet', must: 1, cape: '#8e2438' }, knight: { top: 'armor', tc: '#aab2c0', pc: '#6c7482', hat: 'helmet' },
  soldier: { top: 'tunic', tc: '#5c7a48', pc: '#44603a', hat: 'army' }, police: { top: 'tunic', tc: '#2c4f9e', pc: '#1f3470', hat: 'police' }, doctor: { top: 'coat', tc: '#ffffff', pc: '#5a7a9a', hair: 'short', steth: 1 }, nurse: { top: 'dress', tc: '#f4fbff', hat: 'nurse', hair: 'bun', fem: 1 },
  teacher: { top: 'suit', tc: '#6a5a8a', glasses: 1, hair: 'bun', fem: 1 }, student: { top: 'shirt', tc: '#ffffff', pc: '#2c3a66', hair: 'short', h: 0.8, hs: 1.12, pack: '#e0504a' }, scientist: { top: 'coat', tc: '#ffffff', glasses: 1, hair: 'spiky', hairc: '#d9d9e2' },
  farmer: { top: 'shirt', tc: '#c9543f', pc: '#3f5f9a', hat: 'straw' }, shepherd: { top: 'robe', tc: '#9a7a52', hat: 'kalpak', beard: 'short' }, merchant: { top: 'robe', tc: '#2f8a6a', hat: 'turban', must: 1, belt: '#ffd24a', stout: 1 }, thief: { top: 'shirt', tc: '#2b2b33', pc: '#1c1c22', hat: 'hood', hc: '#2b2b33', mask: 1 },
  pirate: { top: 'tunic', tc: '#b5303c', pc: '#2b2b33', hat: 'pirate', beard: 'short', patch: 1 }, wizard: { top: 'robe', tc: '#3d3a9e', hat: 'wizard', hc: '#3d3a9e', beard: 'long', hairc: '#e4e0ec' }, witch: { top: 'robe', tc: '#2b2440', hat: 'wizard', hc: '#2b2440', hair: 'long', hairc: '#3a8a4a', fem: 1 },
  chef: { top: 'coat', tc: '#ffffff', hat: 'chef', must: 1, stout: 1 }, builder: { top: 'shirt', tc: '#ff9a2a', pc: '#3f5f9a', hat: 'hard' }, business: { top: 'suit', tc: '#2c3144', pc: '#2c3144', hair: 'short', tie: '#c9302e' }, boss: { top: 'suit', tc: '#1d2030', pc: '#1d2030', hair: 'side', tie: '#ffd24a', stout: 1 },
  programmer: { top: 'shirt', tc: '#3a3f55', pc: '#2b2e3c', hat: 'hood', hc: '#3a3f55', glasses: 1 }, athlete: { top: 'shirt', tc: '#ff5a3c', pc: '#2b2b33', hair: 'short', band: 1 }, astronaut: { top: 'armor', tc: '#f2f4f8', pc: '#dfe3ea', hat: 'astro' }, firefighter: { top: 'coat', tc: '#d9a12e', pc: '#3a3a44', hat: 'hard', hc: '#d9302e' },
  pilot: { top: 'suit', tc: '#27386e', pc: '#27386e', hat: 'police', hc: '#27386e' }, judge: { top: 'robe', tc: '#1c1c22', hair: 'long', hairc: '#eeeeee' }, elder: { top: 'robe', tc: '#f4efe3', hat: 'turban', beard: 'long', hairc: '#e4e0ec' }, monk: { top: 'robe', tc: '#c9742e', hair: 'bald' },
  robot: { top: 'armor', tc: '#9aa3b2', pc: '#7a8392', skin: '#c3cad6', hat: 'antenna', hair: 'bald', robo: 1 }, alien: { top: 'tunic', tc: '#7a4ad9', skin: '#8fe07a', hair: 'bald', hat: 'antenna', bigeye: 1 }, ghost: { top: 'robe', tc: '#f4f6ff', skin: '#f4f6ff', hair: 'bald', ghost: 1 }, zombie: { top: 'shirt', tc: '#6a705a', skin: '#9ac08a', hair: 'spiky', hairc: '#3a3a30' },
  angel: { top: 'robe', tc: '#ffffff', hat: 'halo', hair: 'long', hairc: '#f6d870', wings: 1 }, devil: { top: 'suit', tc: '#7a1420', skin: '#e0503c', hat: 'horns', hair: 'bald', beard: 'short', hairc: '#1c1c22' }, clown: { top: 'shirt', tc: '#ffd23a', pc: '#3d8dff', hair: 'afro', hairc: '#e0403c', nose: '#e0403c' },
  singer: { top: 'dress', tc: '#e03c8a', hair: 'long', fem: 1 }, hunter: { top: 'tunic', tc: '#5a6a3a', pc: '#4a3a2a', hat: 'borik', hc: '#7a5a3a', beard: 'short' }, fisherman: { top: 'coat', tc: '#e0b03c', hat: 'straw', beard: 'short' }, sailor: { top: 'shirt', tc: '#ffffff', pc: '#27386e', hat: 'cap', hc: '#ffffff' },
  cowboy: { top: 'shirt', tc: '#b5673c', pc: '#3f5f9a', hat: 'cowboy', must: 1 }, ninja: { top: 'tunic', tc: '#1c1c22', pc: '#1c1c22', hat: 'hood', hc: '#1c1c22', mask: 1 }, hero: { top: 'tunic', tc: '#2f6fe0', pc: '#27386e', cape: '#e0302e', hair: 'short', mask: 1 }, detective: { top: 'coat', tc: '#a8895a', hat: 'tophat', hc: '#6a5236', must: 1 },
  servant: { top: 'tunic', tc: '#8a7a6a', pc: '#5a4a3a', hair: 'short' }, beggar: { top: 'robe', tc: '#7a6a52', hair: 'spiky', beard: 'short', hairc: '#6a6a6a' }, rich: { top: 'suit', tc: '#3a2a5a', hat: 'tophat', hc: '#1c1c22', must: 1, stout: 1, tie: '#ffd24a' }, bride: { top: 'robe', tc: '#ffffff', hat: 'veil', hair: 'long', fem: 1 }, groom: { top: 'suit', tc: '#1c1c22', pc: '#1c1c22', hair: 'short', tie: '#ffffff' },
  mother: { top: 'dress', tc: '#3f9a8a', hair: 'bun', fem: 1 }, father: { top: 'shirt', tc: '#4a6aa8', hair: 'short', must: 1 }, grandma: { top: 'dress', hat: 'scarf', hc: '#e9dcc6', hairc: '#e4e0ec', tc: '#8a5a7a', fem: 1, glasses: 1 }, grandpa: { top: 'coat', hair: 'side', hairc: '#e4e0ec', beard: 'short', tc: '#6a7a5a', hat: 'borik', hc: '#5a4a3a' },
  kazakh_woman: { top: 'robe', tc: '#b5303c', hat: 'saukele', hair: 'long', fem: 1, belt: '#ffd24a' }, akyn: { top: 'robe', tc: '#2f6f5a', hat: 'kalpak', beard: 'short', belt: '#c9a12e' },
};
const PAL = ['#e0504a', '#3d8dff', '#3fbf6a', '#ffb02e', '#9b6bff', '#ff7ab0', '#2fb5b0', '#f2f0e8', '#ff8a2e', '#5a6ad9'], HAIRC = ['#2b2018', '#4a3020', '#7a4a26', '#1c1c22', '#b8782e', '#d9b45a'];
function makeLook(role, seed, over) { const r = rnd(seed + 1), b = ROLE[role] || ROLE.man, a = Object.assign({ role }, b); a.skin = b.skin || SKIN[Math.floor(r() * 5)]; a.hairc = b.hairc || HAIRC[Math.floor(r() * HAIRC.length)]; a.tc = b.tc || PAL[seed % PAL.length]; a.pc = b.pc || ['#2c3a66', '#3a3a44', '#5a4030', '#27486e'][Math.floor(r() * 4)]; a.h = b.h || (b.fem ? 0.95 : 1) * (0.96 + r() * 0.08); a.hs = b.hs || 1; return Object.assign(a, over || {}); }
// ---------------------------------------------------------------- рисование
function limb(pts, w, col, lw) { X.lineCap = X.lineJoin = 'round'; X.beginPath(); pts.forEach((p, i) => i ? X.lineTo(p[0], p[1]) : X.moveTo(p[0], p[1])); if (FLAT) { X.lineWidth = (BD.stick ? 7 : w * (BD.lk || 1)) + 1; X.strokeStyle = FLAT; X.stroke(); return; } if (RM && !CINE) return limbMode(w, col, lw); if (!NOINK) { X.lineWidth = w + lw * 2 * INKK; X.strokeStyle = INKC; X.stroke(); } X.lineWidth = w; X.strokeStyle = col; X.stroke(); }
function legIK(hx, hy, fx, fy, L) { let dx = fx - hx, dy = fy - hy, d = Math.hypot(dx, dy); const m = 2 * L - 0.5; if (d > m) { fx = hx + dx / d * m; fy = hy + dy / d * m; dx = fx - hx; dy = fy - hy; d = m; } const a = Math.atan2(dy, dx), b = Math.acos(clamp(d / (2 * L), -1, 1)); return [[hx, hy], [hx + C_(a - b) * L, hy + S_(a - b) * L], [fx, fy]]; }
function drawFace(a, ex, talk, t, lw) { const F = EX[ex] || EX.neutral, fx = 9, big = a.bigeye ? 1.5 : 1, er = 11 * big, lk = F.look || [0.25, 0.1]; const blink = ((t * 0.9 + (a.seed || 0) * 0.37) % 3.1) < 0.11;
  for (const s of [-1, 1]) { const ex0 = fx + s * 19, ey = -4; X.save(); X.translate(ex0, ey); X.strokeStyle = INK; X.lineWidth = lw; X.lineCap = 'round';
    if (a.robo) { rr(-10, -8, 20, 16, 4, '#49f2ff', lw); X.restore(); continue; }
    if (F.e === 'happy') { X.beginPath(); X.arc(0, 5, 10, Math.PI * 1.15, Math.PI * 1.85); X.stroke(); }
    else if (F.e === 'closed' || (blink && ['open', 'half'].includes(F.e))) { X.beginPath(); X.moveTo(-10, 0); X.quadraticCurveTo(0, 6, 10, 0); X.stroke(); }
    else if (F.e === 'squint') { X.beginPath(); X.moveTo(-9 * s, -5); X.lineTo(8 * s, 1); X.lineTo(-9 * s, 6); X.stroke(); }
    else if (F.e === 'x') { X.beginPath(); X.moveTo(-8, -8); X.lineTo(8, 8); X.moveTo(8, -8); X.lineTo(-8, 8); X.stroke(); }
    else if (F.e === 'heart') { X.fillStyle = '#ff3c6e'; X.beginPath(); X.moveTo(0, 9); X.bezierCurveTo(-16, -3, -8, -14, 0, -5); X.bezierCurveTo(8, -14, 16, -3, 0, 9); X.fill(); }
    else { const w = F.e === 'wide' ? 1.3 : 1; ell(0, 0, er * 0.86 * w, er * w, '#fff', lw); const pr = er * (F.e === 'wide' ? 0.36 : 0.5); ell(lk[0] * er * 0.38, lk[1] * er * 0.4, pr, pr, a.bigeye ? '#111' : INK); ell(lk[0] * er * 0.38 - pr * 0.3, lk[1] * er * 0.4 - pr * 0.35, pr * 0.3, pr * 0.3, '#fff');
      if (F.e === 'half') { X.fillStyle = a.skin; X.beginPath(); X.ellipse(0, -er * 0.3, er * 0.98 * w, er * 0.8, 0, Math.PI, 0); X.fill(); X.beginPath(); X.moveTo(-er, -er * 0.18); X.lineTo(er, -er * 0.18); X.stroke(); } }
    if (F.b) { X.beginPath(); X.moveTo(-11, -er - 9 + s * F.b * 5); X.lineTo(11, -er - 9 - s * F.b * 5); X.lineWidth = lw * 1.2; X.strokeStyle = INK; X.stroke(); }
    X.restore(); }
  if (a.glasses) { X.strokeStyle = INK; X.lineWidth = lw * 0.8; for (const s of [-1, 1]) { X.beginPath(); X.arc(fx + s * 19, -4, 15, 0, 6.2832); X.stroke(); } X.beginPath(); X.moveTo(fx - 4, -4); X.lineTo(fx + 4, -4); X.stroke(); }
  if (a.patch) { ell(fx + 19, -4, 13, 13, '#1c1c22'); X.strokeStyle = '#1c1c22'; X.lineWidth = lw * 0.7; X.beginPath(); X.moveTo(-50, -30); X.lineTo(52, 8); X.stroke(); }
  if (a.mask) { X.fillStyle = a.role === 'hero' ? '#e0302e' : '#1c1c22'; X.globalAlpha = 0.9; rr(-48, -18, 96, 26, 12, X.fillStyle); X.globalAlpha = 1; for (const s of [-1, 1]) { ell(fx + s * 19, -4, 9, 10, '#fff', lw * 0.6); ell(fx + s * 19 + 2, -3, 4.5, 4.5, INK); } }
  if (F.blush) { X.fillStyle = 'rgba(255,80,120,0.4)'; for (const s of [-1, 1]) { X.beginPath(); X.ellipse(fx + s * 31, 14, 9, 6, 0, 0, 6.2832); X.fill(); } }
  if (a.nose) ell(fx + 2, 9, 9, 9, a.nose, lw * 0.6);
  // рот
  X.save(); X.translate(fx + 1, 27); X.strokeStyle = INK; X.lineWidth = lw; X.lineCap = 'round'; let mo = F.m, mm = F.mm == null ? 0.5 : F.mm; if (talk > 0.06) { mo = 'open'; mm = 0.15 + talk * 0.9; }
  if (a.robo) { rr(-16, -4, 32, 8 + (talk > 0.06 ? talk * 12 : 0), 3, '#49f2ff', lw * 0.7); }
  else if (mo === 'smile') { X.beginPath(); X.arc(0, -9, 15, 0.22 * Math.PI, 0.78 * Math.PI); X.stroke(); }
  else if (mo === 'frown') { X.beginPath(); X.arc(0, 13, 13, 1.25 * Math.PI, 1.75 * Math.PI); X.stroke(); }
  else if (mo === 'flat') { X.beginPath(); X.moveTo(-10, 2); X.lineTo(10, 2); X.stroke(); }
  else if (mo === 'smirk') { X.beginPath(); X.moveTo(-10, 3); X.quadraticCurveTo(2, 6, 13, -4); X.stroke(); }
  else if (mo === 'wavy') { X.beginPath(); for (let i = 0; i <= 10; i++) { const xx = -12 + i * 2.4, yy = 2 + S_(i * 1.7) * 2.6; i ? X.lineTo(xx, yy) : X.moveTo(xx, yy); } X.stroke(); }
  else if (mo === 'teeth') { rr(-13, -5, 26, 13, 5, '#fff', lw); X.beginPath(); X.moveTo(-13, 1.5); X.lineTo(13, 1.5); X.lineWidth = lw * 0.6; X.stroke(); }
  else { const hh = mo === 'o' ? 9 : 4 + 13 * mm, ww = mo === 'o' ? 7 : mo === 'grin' ? 16 : 13; X.beginPath(); if (mo === 'grin') { X.moveTo(-ww, -3); X.quadraticCurveTo(0, -7, ww, -3); X.quadraticCurveTo(0, hh * 2.1, -ww, -3); } else X.ellipse(0, hh * 0.4, ww, hh, 0, 0, 6.2832); X.fillStyle = '#5a1020'; X.fill(); X.stroke(); X.save(); X.clip(); ell(0, hh * 1.2, ww * 0.7, hh * 0.6, '#ff6f8a'); if (mo !== 'o') { X.fillStyle = '#fff'; X.fillRect(-ww, -8, ww * 2, 6); } X.restore(); }
  X.restore();
  if (F.tears) { X.fillStyle = '#6fd0ff'; for (const s of [-1, 1]) { const k = (t * 1.7 + (s > 0 ? 0.5 : 0)) % 1; X.globalAlpha = 1 - k; X.beginPath(); X.ellipse(fx + s * 19, 10 + k * 46, 4.5, 8, 0, 0, 6.2832); X.fill(); } X.globalAlpha = 1; }
  if (F.sweat) { const k = (t * 1.3) % 1; X.fillStyle = '#7fd8ff'; X.strokeStyle = INK; X.lineWidth = lw * 0.5; X.beginPath(); X.moveTo(46, -30 + k * 20); X.quadraticCurveTo(54, -18 + k * 20, 46, -12 + k * 20); X.quadraticCurveTo(38, -18 + k * 20, 46, -30 + k * 20); X.fill(); X.stroke(); } }
// лицо силуэта: белые глаза, маленький рот
// лицо для других конструкций героя: чиби (большие глаза), кубики (квадратные), точки
function altFace(a, ex, talk, t) { const F = EX[ex] || EX.neutral, kind = BD.face, fx = 9, lk = F.look || [0.25, 0.1], blink = ((t * 0.9 + (a.seed || 0) * 0.37) % 3.4) < 0.12, e = F.e || 'open', neon = RM && RM.m === 'neon', C1 = neon ? '#eaf6ff' : (RM && RM.m === 'duo' && lum(a.skin) < 0.52 && !BD.stick ? '#f4f1e8' : '#17171d'), happy = e === 'happy' || e === 'closed';
  X.lineCap = 'round';
  for (const s of [-1, 1]) { const x = fx + s * (kind === 'chibi' ? 21 : 18), y = kind === 'chibi' ? 2 : -4;
    if (blink || happy) { X.strokeStyle = C1; X.lineWidth = 4; X.beginPath(); X.arc(x, y + (happy ? 4 : -2), kind === 'chibi' ? 11 : 8, happy ? Math.PI * 1.15 : Math.PI * 0.15, happy ? Math.PI * 1.85 : Math.PI * 0.85); X.stroke(); }
    else if (kind === 'chibi') { X.fillStyle = C1; X.beginPath(); X.ellipse(x, y, 11, 15 * (e === 'wide' ? 1.15 : 1), 0, 0, 6.2832); X.fill(); X.fillStyle = neon ? '#0a0a18' : '#ffffff'; X.beginPath(); X.arc(x + 3.5 + lk[0] * 3, y - 5 + lk[1] * 3, 4.4, 0, 6.2832); X.fill(); X.beginPath(); X.arc(x - 3, y + 6, 2.2, 0, 6.2832); X.fill(); }
    else if (kind === 'block') { X.fillStyle = C1; X.fillRect(x - 6 + lk[0] * 4, y - 7 + lk[1] * 4, 12, e === 'wide' ? 17 : 13); }
    else { X.fillStyle = C1; X.beginPath(); X.arc(x + lk[0] * 5, y + lk[1] * 5, e === 'wide' ? 6.2 : 4.6, 0, 6.2832); X.fill(); }
    if (F.b) { X.strokeStyle = C1; X.lineWidth = 3.4; X.beginPath(); X.moveTo(x - 10, y - 20 - s * F.b * 5); X.lineTo(x + 10, y - 20 + s * F.b * 5); X.stroke(); } }
  if (kind === 'chibi' && !neon) { X.fillStyle = 'rgba(255,120,140,0.42)'; for (const s of [-1, 1]) { X.beginPath(); X.ellipse(fx + s * 34, 20, 9, 5.5, 0, 0, 6.2832); X.fill(); } }
  const m = F.m || 'smile', my = kind === 'chibi' ? 30 : 26; if (talk > 0.12) { X.fillStyle = neon ? C1 : '#b3404a'; if (kind === 'block') X.fillRect(fx - 8, my - 3, 16, 5 + talk * 12); else { X.beginPath(); X.ellipse(fx, my, 5 + talk * 4, 3 + talk * 8, 0, 0, 6.2832); X.fill(); } }
  else { X.strokeStyle = C1; X.lineWidth = 3.4; X.beginPath(); if (kind === 'block') { X.moveTo(fx - 9, my); X.lineTo(fx + 9, my); } else if (m === 'o') X.arc(fx, my, 4.5, 0, 6.2832); else if (m === 'grin' || m === 'smile') X.arc(fx, my - 8, 12, Math.PI * 0.22, Math.PI * 0.78); else if (m === 'frown' || m === 'sad' || m === 'down') X.arc(fx, my + 12, 12, Math.PI * 1.25, Math.PI * 1.75); else { X.moveTo(fx - 7, my); X.lineTo(fx + 7, my); } X.stroke(); } }
function cineFace(a, ex, talk, t) { const F = EX[ex] || EX.neutral, fx = 9, lk = F.look || [0.25, 0.1], blink = ((t * 0.9 + (a.seed || 0) * 0.37) % 3.4) < 0.12, e = F.e || 'open', wide = e === 'wide' ? 1.3 : e === 'narrow' || e === 'squint' ? 0.6 : 1;
  for (const s of [-1, 1]) { const x = fx + s * 19, y = -4; if (blink || e === 'happy' || e === 'closed') { X.strokeStyle = '#fff'; X.lineWidth = 4.5; X.lineCap = 'round'; X.beginPath(); X.arc(x, y + (e === 'happy' ? 4 : -2), 9, e === 'happy' ? Math.PI * 1.15 : Math.PI * 0.15, e === 'happy' ? Math.PI * 1.85 : Math.PI * 0.85); X.stroke(); }
    else { X.fillStyle = '#fff'; X.beginPath(); X.ellipse(x, y, 9.5, 12.5 * wide, 0, 0, 6.2832); X.fill(); X.fillStyle = '#0b0b10'; X.beginPath(); X.arc(x + lk[0] * 9, y + lk[1] * 9, 4.6, 0, 6.2832); X.fill(); }
    if (F.b) { X.strokeStyle = '#fff'; X.lineWidth = 3.4; X.lineCap = 'round'; X.beginPath(); X.moveTo(x - 10, -24 - s * F.b * 5); X.lineTo(x + 10, -24 + s * F.b * 5); X.stroke(); } }
  const m = F.m || 'smile', my = 27; if (talk > 0.12) { X.fillStyle = '#ffb9a6'; X.beginPath(); X.ellipse(fx, my, 6 + talk * 4, 3 + talk * 9, 0, 0, 6.2832); X.fill(); }
  else { X.strokeStyle = '#fff'; X.lineWidth = 3.6; X.lineCap = 'round'; X.beginPath(); if (m === 'o') { X.arc(fx, my, 5, 0, 6.2832); } else if (m === 'grin' || m === 'smile') { X.arc(fx, my - 8, 12, Math.PI * 0.22, Math.PI * 0.78); } else if (m === 'frown' || m === 'sad' || m === 'down') { X.arc(fx, my + 12, 12, Math.PI * 1.25, Math.PI * 1.75); } else { X.moveTo(fx - 7, my); X.lineTo(fx + 7, my); } X.stroke(); } }
function drawHairBack(a, lw) { const c = a.hairc; if (a.hat === 'scarf' || a.hat === 'veil') { X.beginPath(); X.moveTo(-58, -20); X.quadraticCurveTo(-74, 60, -46, 96); X.lineTo(46, 96); X.quadraticCurveTo(74, 60, 58, -20); X.closePath(); fs(a.hat === 'veil' ? 'rgba(255,255,255,0.85)' : a.hc || '#e9dcc6', lw); return; }
  if (a.hair === 'long') { X.beginPath(); X.moveTo(-56, -24); X.quadraticCurveTo(-76, 50, -52, 92); X.lineTo(40, 92); X.quadraticCurveTo(70, 50, 56, -24); X.closePath(); fs(c, lw); }
  if (a.hair === 'afro') ell(0, -16, 80, 78, c, lw); if (a.hair === 'pig') for (const s of [-1, 1]) ell(s * 62, 10, 16, 30, c, lw, s * 0.3); if (a.hair === 'bun') ell(-34, -58, 24, 24, c, lw); if (a.hair === 'pony') { X.beginPath(); X.moveTo(-46, -30); X.quadraticCurveTo(-96, -10, -78, 60); X.quadraticCurveTo(-60, 20, -44, 0); X.closePath(); fs(c, lw); } }
function drawHairFront(a, lw) { const c = a.hairc, h = a.hair || 'short'; if (['scarf', 'veil', 'hood', 'astro', 'helmet', 'army'].includes(a.hat) || h === 'bald') return;
  if (h === 'side') { for (const s of [-1, 1]) { X.beginPath(); X.ellipse(s * 50, -6, 12, 24, 0, 0, 6.2832); fs(c, lw); } return; }
  X.beginPath(); if (h === 'spiky') { X.moveTo(-54, -14); for (let i = 0; i <= 6; i++) { const x = -54 + i * 18; X.lineTo(x + 4, -62 - (i % 2 ? 6 : 20) - (i === 3 ? 8 : 0)); X.lineTo(x + 13, -44); } X.lineTo(55, -14); X.quadraticCurveTo(20, -34, -54, -14); }
  else { X.moveTo(-56, -6); X.quadraticCurveTo(-60, -66, 0, -64); X.quadraticCurveTo(60, -66, 56, -8); X.quadraticCurveTo(46, -34, 16, -38); X.quadraticCurveTo(-30, -40, -56, -6); } X.closePath(); fs(c, lw); }
function drawHat(a, lw, t) { const k = a.hat, hc = a.hc; if (!k) return;
  if (k === 'crown') { path([[-42, -50], [-48, -92], [-24, -70], [0, -100], [24, -70], [48, -92], [42, -50]]); fs('#ffd24a', lw); for (const x of [-24, 0, 24]) ell(x, -60, 5, 5, ['#e0302e', '#3d8dff', '#3fbf6a'][(x + 24) / 24]); }
  else if (k === 'kalpak') { path([[-56, -40], [-36, -70], [0, -128], [36, -70], [56, -40], [30, -52], [0, -46], [-30, -52]]); fs('#f6f2e8', lw); path([[-56, -40], [-30, -52], [0, -46], [30, -52], [56, -40], [34, -34], [-34, -34]]); fs('#1c1c22', lw); }
  else if (k === 'borik') { X.beginPath(); X.moveTo(-50, -44); X.quadraticCurveTo(0, -116, 50, -44); X.closePath(); fs(hc || '#8e2438', lw); rr(-58, -54, 116, 24, 12, '#6a4a30', lw); ell(0, -92, 7, 7, '#ffd24a', lw * 0.6); }
  else if (k === 'saukele') { path([[-40, -44], [-16, -150], [16, -150], [40, -44]]); fs('#b5303c', lw); rr(-46, -56, 92, 18, 6, '#ffd24a', lw); for (let i = 0; i < 4; i++) ell(0, -74 - i * 20, 5, 5, '#ffd24a'); emo('🪶', 0, -150, 44); }
  else if (k === 'cap' || k === 'police') { X.beginPath(); X.moveTo(-54, -34); X.quadraticCurveTo(-50, -84, 0, -82); X.quadraticCurveTo(50, -84, 54, -34); X.closePath(); fs(hc || (k === 'police' ? '#1f3470' : '#e0504a'), lw); rr(10, -44, 66, 14, 7, shade(hc || (k === 'police' ? '#1f3470' : '#e0504a'), -0.25), lw); if (k === 'police') ell(14, -60, 8, 9, '#ffd24a', lw * 0.6); }
  else if (k === 'helmet' || k === 'army') { X.beginPath(); X.moveTo(-60, -8); X.quadraticCurveTo(-64, -84, 0, -82); X.quadraticCurveTo(64, -84, 60, -8); X.lineTo(44, -22); X.lineTo(-44, -22); X.closePath(); fs(k === 'army' ? '#5c7a48' : '#b8c0cc', lw); if (k === 'helmet') { rr(4, -28, 12, 34, 4, '#9aa3b2', lw); path([[0, -82], [-6, -112], [8, -84]]); fs('#e0302e', lw); } }
  else if (k === 'hard') { X.beginPath(); X.moveTo(-56, -36); X.quadraticCurveTo(-52, -92, 0, -90); X.quadraticCurveTo(52, -92, 56, -36); X.closePath(); fs(hc || '#ffd23a', lw); rr(-64, -44, 128, 14, 7, hc || '#ffd23a', lw); }
  else if (k === 'chef') { rr(-40, -66, 80, 30, 6, '#fff', lw); X.beginPath(); for (const [x, y, r] of [[-30, -86, 24], [0, -98, 28], [30, -86, 24]]) { X.moveTo(x + r, y); X.arc(x, y, r, 0, 6.2832); } fs('#fff', lw); }
  else if (k === 'wizard') { path([[-50, -44], [-10, -150], [14, -120], [50, -44]]); fs(hc || '#3d3a9e', lw); ell(0, -44, 76, 13, hc || '#3d3a9e', lw); emo('⭐', 6, -76, 22); }
  else if (k === 'turban') { X.beginPath(); X.moveTo(-58, -30); X.quadraticCurveTo(-62, -96, 0, -94); X.quadraticCurveTo(62, -96, 58, -30); X.quadraticCurveTo(0, -52, -58, -30); fs('#f6f2e8', lw); X.strokeStyle = 'rgba(0,0,0,0.25)'; X.lineWidth = lw * 0.7; X.beginPath(); X.moveTo(-50, -60); X.quadraticCurveTo(0, -84, 50, -52); X.moveTo(-54, -44); X.quadraticCurveTo(0, -66, 54, -40); X.stroke(); ell(0, -70, 7, 9, '#e0302e', lw * 0.6); }
  else if (k === 'scarf') { X.beginPath(); X.moveTo(-58, 10); X.quadraticCurveTo(-64, -70, 0, -68); X.quadraticCurveTo(64, -70, 58, 10); X.quadraticCurveTo(50, -30, 14, -40); X.quadraticCurveTo(-34, -40, -58, 10); fs(hc || '#e9dcc6', lw); }
  else if (k === 'veil') { X.beginPath(); X.moveTo(-58, 0); X.quadraticCurveTo(-62, -70, 0, -68); X.quadraticCurveTo(62, -70, 58, 0); X.quadraticCurveTo(40, -40, 0, -44); X.quadraticCurveTo(-40, -40, -58, 0); fs('#fff', lw); }
  else if (k === 'hood') { X.beginPath(); X.moveTo(-62, 30); X.quadraticCurveTo(-72, -76, 0, -76); X.quadraticCurveTo(72, -76, 62, 30); X.quadraticCurveTo(56, -36, 10, -44); X.quadraticCurveTo(-44, -40, -52, 30); X.closePath(); fs(hc || '#3a3f55', lw); }
  else if (k === 'tophat') { rr(-36, -128, 72, 76, 6, hc || '#1c1c22', lw); rr(-60, -58, 120, 14, 7, hc || '#1c1c22', lw); X.fillStyle = '#b5303c'; X.fillRect(-34, -72, 68, 10); }
  else if (k === 'cowboy' || k === 'straw') { const c = k === 'straw' ? '#e9c86a' : '#8a5a36'; X.beginPath(); X.moveTo(-36, -44); X.quadraticCurveTo(-34, -100, 0, -90); X.quadraticCurveTo(34, -100, 36, -44); X.closePath(); fs(c, lw); ell(0, -44, 86, 13, c, lw); }
  else if (k === 'pirate') { X.beginPath(); X.moveTo(-70, -40); X.quadraticCurveTo(-40, -100, 0, -94); X.quadraticCurveTo(40, -100, 70, -40); X.quadraticCurveTo(0, -58, -70, -40); fs('#1c1c22', lw); emo('☠️', 0, -52, 30); }
  else if (k === 'nurse') { rr(-30, -84, 60, 30, 6, '#fff', lw); X.fillStyle = '#e0302e'; X.fillRect(-4, -78, 8, 18); X.fillRect(-9, -73, 18, 8); }
  else if (k === 'grad') { path([[-60, -62], [0, -82], [60, -62], [0, -42]]); fs('#1c1c22', lw); rr(-34, -58, 68, 18, 4, '#1c1c22', lw); }
  else if (k === 'antenna') { X.strokeStyle = INK; X.lineWidth = lw; X.beginPath(); X.moveTo(0, -56); X.lineTo(0, -88); X.stroke(); ell(0, -92, 8, 8, '#ff4a4a', lw * 0.6); }
  else if (k === 'horns') { for (const s of [-1, 1]) { path([[s * 30, -48], [s * 46, -84], [s * 46, -44]]); fs('#f2e6d0', lw); } }
  else if (k === 'halo') { X.strokeStyle = '#ffd24a'; X.lineWidth = 8; X.beginPath(); X.ellipse(0, -84 + S_(t * 2) * 2, 34, 9, 0, 0, 6.2832); X.stroke(); }
  else if (k === 'astro') { X.globalAlpha = 0.35; ell(0, -2, 76, 78, '#bfe6ff'); X.globalAlpha = 1; ell(0, -2, 76, 78, null, lw * 1.3); X.strokeStyle = 'rgba(255,255,255,0.8)'; X.lineWidth = 6; X.beginPath(); X.arc(0, -2, 62, -2.2, -1.4); X.stroke(); } }
// P: {x,y (стопы на экране), s (пикс/м), dir, act, at (время действия), w (путь, м), expr, talk 0..1, hold, t, alpha}
function puppet(a, P) { const t = P.t, k = P.s * 1.72 / 340 * (a.h || 1) * (BD.bk || 1), lw = 4.2 / Math.sqrt(a.h || 1); let pose = (ACT[P.act] || ACT.idle)(P.at, P.w || 0); const base = { dy: 0, dx: 0, lean: 0, head: 0, rot: 0, la: [-7, 10], ra: [9, 10], fl: [0, 0], fr: [0, 0] }; pose = Object.assign(base, pose);
  let dir = P.dir || 1; if (pose.flip) dir = -dir; const air = pose.air ? 1 : 0;
  // тень
  if (!P.noShadow) { X.fillStyle = CINE ? 'rgba(0,0,0,0.42)' : 'rgba(0,0,0,0.2)'; X.beginPath(); X.ellipse(P.x, P.y, 52 * k * (pose.rot ? 2 : 1), 11 * k, 0, 0, 6.2832); X.fill(); }
  X.save(); X.translate(P.x + (P.ox || 0), P.y + (P.oy || 0)); X.scale(dir * k, k); if (P.alpha != null) X.globalAlpha *= P.alpha; if (a.ghost) X.globalAlpha *= 0.82;
  if (pose.rot) { X.translate(0, -34 * Math.abs(S_(pose.rot))); X.rotate(pose.rot); }
  const stout = a.stout ? 1.22 : 1, HIP = -112, hx = pose.dx, hy = HIP + pose.dy + (air ? 0 : 0), L = 57, robe = a.top === 'robe' || a.top === 'dress' || a.top === 'coat';
  const sn = S_(pose.lean), cs = C_(pose.lean), TL = 96, sx = hx + sn * TL, sy = hy - cs * TL, hdx = sx + sn * 62, hdy = sy - cs * 62;
  const arm = (side, ang, shadeK) => { const a1 = (ang[0]) * D2R + pose.lean, a2 = a1 + ang[1] * D2R, ox = sx + side * 24 * (BD.tw || 1) * cs, oy = sy + 8 + side * 24 * (BD.tw || 1) * sn, ex = ox + S_(a1) * 44, ey = oy + C_(a1) * 44, hxx = ex + S_(a2) * 42, hyy = ey + C_(a2) * 42; limb([[ox, oy], [ex, ey], [hxx, hyy]], 19, shadeK ? shade(a.tc, shadeK) : a.tc, lw); ell(hxx, hyy, 11, 11, a.skin, lw); return [hxx, hyy, a2]; };
  const footY = air ? 0 : 0, leg = (side, f, shadeK) => { const fx0 = hx * 0 + side * 13 + f[0], fy0 = -f[1] - (air ? -pose.dy * 0 : 0); const pts = air ? [[hx + side * 12, hy], [hx + side * 13 + f[0] * 0.5, hy + L], [hx + side * 13 + f[0], hy + 2 * L - 2]] : legIK(hx + side * 12, hy, fx0, fy0 - 6, L); if (!a.ghost) { limb(pts, 23, shadeK ? shade(a.pc, shadeK) : a.pc, lw); const f2 = pts[2]; rr(f2[0] - 12, f2[1] - 7, 34, 15, 7, a.shoe || '#3a2a24', lw); } };
  // плащ, крылья, рюкзак
  if (a.wings) { emo('🪽', sx - 44, sy + 60, 120, { flip: true }); }
  if (a.cape) { X.beginPath(); X.moveTo(sx - 30, sy + 2); X.quadraticCurveTo(sx - 70 - S_(t * 3) * 6, sy + 110, sx - 44 + S_(t * 2.2) * 8, hy + 96); X.lineTo(sx + 10, hy + 80); X.lineTo(sx + 26, sy + 2); X.closePath(); fs(a.cape, lw); }
  if (a.pack) rr(sx - 52, sy + 6, 34, 64, 12, a.pack, lw);
  arm(-1, pose.la, -0.22); leg(-1, pose.fl, -0.22);
  if (!robe) leg(1, pose.fr, 0);
  // торс
  X.save(); X.translate(hx, hy); X.rotate(pose.lean); const tw = 35 * stout * (BD.tw || 1), bw = 31 * stout * (BD.tw || 1), bot = a.top === 'robe' ? 100 : a.top === 'coat' ? 62 : a.top === 'dress' ? 58 : 10, fl2 = a.top === 'robe' ? 46 : a.top === 'dress' ? 50 : a.top === 'coat' ? 38 : bw;
  if (a.ghost) { X.beginPath(); X.moveTo(-tw, -TL + 12); X.quadraticCurveTo(0, -TL - 12, tw, -TL + 12); X.lineTo(48, 96); for (let i = 0; i < 4; i++) X.quadraticCurveTo(36 - i * 24, 76 + S_(t * 5 + i) * 6, 24 - i * 24, 96); X.closePath(); fs(a.tc, lw); }
  else { X.beginPath(); X.moveTo(-tw, -TL + 14); X.quadraticCurveTo(-tw, -TL - 4, -tw + 16, -TL - 4); X.lineTo(tw - 16, -TL - 4); X.quadraticCurveTo(tw, -TL - 4, tw, -TL + 14); X.lineTo(fl2 * (stout > 1 ? 1.1 : 1), bot); X.lineTo(-fl2 * (stout > 1 ? 1.1 : 1), bot); X.closePath(); fs(a.tc, lw); }
  if (a.top === 'suit' || a.top === 'coat') { X.strokeStyle = 'rgba(0,0,0,0.3)'; X.lineWidth = lw * 0.8; X.beginPath(); X.moveTo(6, -TL - 2); X.lineTo(6, bot); X.stroke(); if (a.top === 'suit') { path([[-8, -TL - 2], [6, -TL + 26], [22, -TL - 2]]); fs('#fff'); path([[4, -TL + 2], [12, -TL + 2], [10, -TL + 40], [6, -TL + 46], [2, -TL + 40]]); fs(a.tie || '#c9302e'); } }
  if (a.top === 'armor') { X.strokeStyle = 'rgba(0,0,0,0.3)'; X.lineWidth = lw * 0.8; X.beginPath(); X.moveTo(-tw, -TL + 40); X.lineTo(tw, -TL + 40); X.moveTo(-bw, -20); X.lineTo(bw, -20); X.stroke(); ell(8, -TL + 22, 8, 8, shade(a.tc, 0.4)); }
  if (a.belt || a.top === 'tunic') rr(-bw - 3, -8, bw * 2 + 6, 13, 4, a.belt || '#5a4030', lw * 0.8);
  if (a.steth) { X.strokeStyle = '#3a3a44'; X.lineWidth = 4; X.beginPath(); X.moveTo(-12, -TL); X.quadraticCurveTo(-6, -TL + 50, 14, -TL + 44); X.stroke(); ell(14, -TL + 46, 6, 6, '#9aa3b2', 2); }
  X.restore();
  if (robe && !a.ghost) { for (const [sd, f] of [[1, pose.fr], [-1, pose.fl]]) { if (a.top === 'robe') { rr(sd * 13 + f[0] - 12, -13 - f[1], 34, 15, 7, a.shoe || '#3a2a24', lw); } else if (sd === 1) leg(1, pose.fr, 0); } }
  // голова
  X.save(); X.translate(hdx, hdy); X.rotate(pose.lean * 0.5 + pose.head); X.scale((a.hs || 1) * (BD.hk || 1), (a.hs || 1) * (BD.hk || 1)); X.translate(0, -(a.hs > 1 ? 6 : 0) + (BD.hy || 0));
  rr(-11, 40, 22, 26, 6, a.skin, lw); drawHairBack(a, lw); ell(0, 0, 54, 58, a.skin, lw); if (a.fem && !a.robo) { X.strokeStyle = INK; X.lineWidth = lw * 0.7; for (const s of [-1, 1]) { X.beginPath(); X.moveTo(9 + s * 19 + 9, -15); X.lineTo(9 + s * 19 + 15, -20); X.stroke(); } }
  if (!FLAT) (CINE ? cineFace : (BD.face ? altFace : drawFace))(a, P.expr || 'neutral', P.talk || 0, t, lw);
  if (a.beard) { const bl = a.beard === 'long' ? 86 : 34; X.beginPath(); X.moveTo(-50, 8); X.quadraticCurveTo(-44, 50 + bl * 0.5, 8, 54 + bl); X.quadraticCurveTo(54, 50 + bl * 0.5, 54, 8); X.quadraticCurveTo(40, 36, 30, 20); X.quadraticCurveTo(9, 50, -12, 20); X.quadraticCurveTo(-26, 36, -50, 8); X.closePath(); fs(a.beardc || a.hairc, lw); }
  if (a.must) { X.beginPath(); X.moveTo(-12, 17); X.quadraticCurveTo(10, 8, 32, 17); X.quadraticCurveTo(10, 26, -12, 17); fs(a.hairc, lw * 0.7); }
  drawHairFront(a, lw); drawHat(a, lw, t); if (a.band) rr(-54, -40, 108, 12, 4, '#fff', lw * 0.7); X.restore();
  const hand = arm(1, pose.ra, 0);
  if (P.hold) { X.save(); X.translate(hand[0], hand[1]); X.rotate(-hand[2] + Math.PI * 0.5 - 0.5); emo(P.hold, 0, 34, 74 * (P.holdSize || 1), {}); X.restore(); }
  X.restore();
  return { hx: P.x + dir * k * hdx, hy: P.y + k * (hdy + ((BD.hy || 0) - 70) * (a.hs || 1) * (BD.hk || 1)), k }; }
// ---------------------------------------------------------------- эмодзи-актёры: животные, предметы, существа
const EMO_SIZE = { '🐭': 0.3, '🐁': 0.3, '🐀': 0.35, '🐹': 0.3, '🐰': 0.5, '🐇': 0.5, '🐱': 0.55, '🐈': 0.6, '🐶': 0.7, '🐕': 0.8, '🦊': 0.8, '🐺': 1.0, '🐻': 1.7, '🐼': 1.6, '🦁': 1.4, '🐯': 1.4, '🐅': 1.4, '🐆': 1.2, '🐴': 1.9, '🐎': 1.9, '🦄': 1.9, '🐮': 1.6, '🐄': 1.6, '🐂': 1.7, '🐷': 0.9, '🐖': 0.9, '🐗': 1.0, '🐑': 1.0, '🐏': 1.1, '🐐': 1.0, '🐪': 2.2, '🐫': 2.2, '🦙': 1.7, '🦒': 3.6, '🐘': 3.0, '🦏': 1.9, '🦛': 1.7,
  '🐵': 0.9, '🐒': 0.9, '🦍': 1.8, '🐔': 0.6, '🐓': 0.65, '🐤': 0.28, '🐥': 0.28, '🦆': 0.5, '🦢': 0.9, '🦅': 1.0, '🦉': 0.6, '🐦': 0.3, '🕊️': 0.4, '🦜': 0.5, '🐧': 0.8, '🦚': 1.2, '🦃': 0.9, '🐸': 0.35, '🐢': 0.5, '🐍': 0.6, '🦎': 0.3, '🐊': 0.9, '🐉': 3.2, '🐲': 2.6, '🦖': 4.0, '🦕': 4.5,
  '🐳': 3.5, '🐋': 4.0, '🐬': 1.3, '🦈': 1.5, '🐟': 0.4, '🐠': 0.4, '🐙': 1.0, '🦀': 0.35, '🐝': 0.25, '🦋': 0.3, '🐜': 0.2, '🕷️': 0.3, '🐌': 0.25, '🐞': 0.2, '🦔': 0.35, '🦇': 0.5, '🦌': 1.8, '🐿️': 0.4, '🦝': 0.6, '🦫': 0.6, '🦘': 1.6, '🐨': 0.8, '🫏': 1.5, '🦬': 2.0, '🐃': 1.8, '🦭': 1.0, '👻': 1.6, '👽': 1.5, '🤖': 1.6, '👹': 2.2, '👾': 1.4, '🧟': 1.7, '⛄': 1.5, '🎃': 0.8, '🧸': 0.7 };
const FLYERS = '🦅🦉🐦🕊️🦜🐝🦋🦇🐉🛸👻🧚🪽', FACES_LEFT = e => !'🐉🐲🦖👻👽🤖👹👾⛄🎃🧸🐸🐵🐻🐼🦁🐯🐮🐷🐭🐹🐰🐱🐶🦊🐺🐔🐧🦉🐙🦀'.includes(e);
const BEAST = { '🐺': ['#9aa0a8', 'long'], '🦊': ['#f07a2a', 'bushy'], '🐻': ['#8a5a36', 'stub'], '🐰': ['#eceae6', 'puff'], '🦁': ['#e0a030', 'tuft'], '🐼': ['#f4f4f4', 'stub'], '🐯': ['#f09a2a', 'long'], '🐮': ['#f4f4f4', 'tuft'], '🐷': ['#f4a6b4', 'curl'], '🐭': ['#b6b6be', 'thin'], '🐹': ['#e8b070', 'stub'], '🐱': ['#f0a030', 'long'], '🐶': ['#c9925a', 'long'], '🐵': ['#8a5a36', 'long'], '🐨': ['#a8a8b0', 'stub'] };
function beast(a, P, h, hop) { const [c, tail] = BEAST[a.e], t = P.t, lw = Math.max(2.5, h * 0.035), ph = P.moving ? P.w * 7.5 / Math.max(0.6, h / P.s) : 0, lie = P.act === 'sleep' || P.act === 'dead' || P.act === 'fall' || P.act === 'faint';
  X.save(); X.translate(P.x, P.y - hop); X.scale(P.dir >= 0 ? 1 : -1, 1); if (P.alpha != null) X.globalAlpha *= P.alpha; const by = lie ? -0.2 * h : -0.44 * h, bob = S_(t * 3 + (a.seed || 0)) * h * 0.008;
  X.lineCap = 'round'; X.beginPath(); X.moveTo(-0.42 * h, by - 0.05 * h); const tw = S_(t * 5 + (a.seed || 0)) * 0.06 * h;
  if (tail === 'bushy') { X.quadraticCurveTo(-0.85 * h, by - 0.3 * h + tw, -0.8 * h, by + 0.12 * h + tw); X.quadraticCurveTo(-0.6 * h, by + 0.14 * h, -0.42 * h, by + 0.06 * h); fs(c, lw); ell(-0.8 * h, by + 0.05 * h + tw, 0.07 * h, 0.09 * h, '#fff', lw * 0.7); }
  else if (tail === 'puff' || tail === 'stub') ell(-0.48 * h, by - 0.04 * h, 0.08 * h, 0.08 * h, tail === 'puff' ? '#fff' : c, lw);
  else { const tk = (tail === 'thin' || tail === 'curl' ? 0.035 : 0.075) * h; X.quadraticCurveTo(-0.72 * h, by - 0.32 * h + tw, -0.66 * h, by - 0.5 * h + tw); X.lineWidth = tk + lw * 2; X.strokeStyle = INK; X.stroke(); X.lineWidth = tk; X.strokeStyle = c; X.stroke(); if (tail === 'tuft') ell(-0.66 * h, by - 0.52 * h + tw, 0.06 * h, 0.06 * h, shade(c, -0.4), lw * 0.7); }
  if (!lie) [[-0.3, 0.6, 1], [0.24, 0.6, 1], [-0.2, 0, 0], [0.34, 0, 0]].forEach(([x, dphi, back], i) => { const a2 = P.moving ? S_(ph + (i % 2 ? Math.PI : 0) + dphi) * 0.5 : 0, lift = P.moving ? Math.max(0, C_(ph + (i % 2 ? Math.PI : 0) + dphi)) * 0.05 * h : 0; limb([[x * h, by + 0.08 * h], [x * h + S_(a2) * 0.3 * h, -lift - 0.03 * h]], 0.085 * h, back ? shade(c, -0.22) : c, lw); });
  ell(0, by + bob, 0.47 * h, (lie ? 0.2 : 0.235) * h, c, lw); if (a.e === '🐼' || a.e === '🐮') ell(-0.12 * h, by - 0.05 * h, 0.16 * h, 0.12 * h, '#2b2b33');
  const hd = 0.6 * h, hx = 0.4 * h, hy = lie ? by - 0.02 * h : by - 0.2 * h + bob + (P.talk > 0.06 ? S_(t * 14) * 0.012 * h : 0); X.save(); X.translate(hx, hy); X.rotate((P.talk > 0.06 ? S_(t * 11) * 0.06 : 0) + (lie ? 0.5 : 0)); X.scale(P.dir >= 0 ? 1 : -1, 1); emo(a.e, 0, hd * 0.5, hd); X.restore(); X.restore();
  return { hx: P.x + (P.dir >= 0 ? 1 : -1) * hx, hy: P.y - hop + hy - hd * 0.62, k: h / 340 }; }
function emoActor(a, P) { const t = P.t, sz = (a.size || EMO_SIZE[a.e] || 1) * P.s, moving = P.moving, fly = FLYERS.includes(a.e) || P.act === 'fly', hop = moving ? Math.abs(S_(P.w * (sz > P.s * 1.3 ? 5 : 9))) * sz * 0.14 : (P.act === 'jump' || P.act === 'cheer' || P.act === 'dance') ? Math.abs(S_(P.at * 6)) * sz * 0.3 : 0;
  const up = fly ? P.s * (1.5 + S_(t * 2.4 + (a.seed || 0)) * 0.2) : 0, talk = P.talk || 0, lying = ['sleep', 'dead', 'fall', 'faint'].includes(P.act), sq = 1 + talk * 0.07 + (lying ? -0.25 : 0) + S_(t * 3 + (a.seed || 0)) * 0.015;
  X.fillStyle = 'rgba(0,0,0,0.2)'; X.beginPath(); X.ellipse(P.x, P.y, sz * 0.42 * (fly ? 0.7 : 1), sz * 0.07, 0, 0, 6.2832); X.fill();
  if (BEAST[a.e] && !a.face) { const hb = beast(a, P, sz, hop); if (P.hold) emo(P.hold, P.x + P.dir * sz * 0.62, P.y - hop - sz * 0.25, Math.min(sz * 0.4, P.s * 0.5)); return hb; }
  const flip = FACES_LEFT(a.e) ? P.dir > 0 : false, rot = lying ? (P.dir > 0 ? 1 : -1) * 1.45 * eOut(seg(P.at, 0, 0.4)) : (talk > 0.06 ? S_(t * 11) * 0.05 : P.act === 'angry' ? S_(t * 30) * 0.05 : 0);
  X.save(); if (P.alpha != null) X.globalAlpha *= P.alpha; emo(a.e, P.x + (P.act === 'scared' || P.act === 'shiver' ? S_(t * 40) * sz * 0.02 : 0), P.y - up - hop - (lying ? sz * 0.12 : 0), sz, { flip, rot, sy: sq, sx: 2 - sq });
  if (a.face) { const cx = P.x, cy = P.y - up - hop - sz * 0.5, u = sz / 200; X.translate(cx, cy); X.scale(u, u); const F = EX[P.expr] || EX.neutral; for (const s of [-1, 1]) { ell(s * 30, -14, 17, 20, '#fff', 5); ell(s * 30 + 4, -12, 8, 8, INK); if (F.b) { X.beginPath(); X.moveTo(s * 30 - 16, -44 + s * F.b * 7); X.lineTo(s * 30 + 16, -44 - s * F.b * 7); X.lineWidth = 6; X.strokeStyle = INK; X.stroke(); } }
    X.beginPath(); if (talk > 0.06) X.ellipse(0, 30, 16, 5 + talk * 18, 0, 0, 6.2832); else if (F.m === 'frown') X.arc(0, 48, 18, 1.25 * Math.PI, 1.75 * Math.PI); else X.arc(0, 18, 18, 0.2 * Math.PI, 0.8 * Math.PI); X.fillStyle = '#5a1020'; if (talk > 0.06) X.fill(); X.lineWidth = 6; X.strokeStyle = INK; X.stroke(); }
  X.restore(); if (P.hold) emo(P.hold, P.x + P.dir * sz * 0.45, P.y - up - hop - sz * 0.1, Math.min(sz * 0.5, P.s * 0.6));
  return { hx: P.x, hy: P.y - up - hop - sz * 1.05, k: sz / 340 }; }
