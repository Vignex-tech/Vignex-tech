'use strict';
// CodeMon demo: a short walk around campus, then one boss fight.
const $ = id => document.getElementById(id);
const canvas = $('c'), ctx = canvas.getContext('2d');
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const coarse = matchMedia('(pointer: coarse)').matches;

// ---- Art: name -> number of animation frames ----
const SHEETS = {aria_idle: 8, aria_walk: 8, vega: 8, sprout_idle: 8, sprout_walk: 8, overfit: 8,
  wisp: 1, prism: 1, lab: 1, center: 1, cottage: 1, plant: 1, gate: 1, fountain: 1, tree: 1, lantern: 1, arena: 1};
const art = {};
const loaded = Promise.all(Object.keys(SHEETS).map(n => new Promise((ok, fail) => {
  const im = new Image(); im.onload = ok; im.onerror = () => fail(new Error('Could not load ' + n));
  im.src = `sprites/${n}.webp`; art[n] = im;
})));
// Draws a sprite standing on (x, y), h pixels tall.
function sprite(n, x, y, h, {t = 0, flip = false, alpha = 1, fps = 7} = {}) {
  const im = art[n], k = SHEETS[n], fw = im.width / k, w = fw * h / im.height;
  ctx.save(); ctx.globalAlpha = alpha; ctx.translate(x, y); if (flip) ctx.scale(-1, 1);
  ctx.drawImage(im, Math.floor(t * fps) % k * fw, 0, fw, im.height, -w / 2, -h, w, h); ctx.restore();
}

// ---- World ----
const MAP = {w: 1600, h: 1000};
const props = [ // n: sprite, h: height, r: half-size of the solid base [x, y]
  {n: 'lab', x: 430, y: 350, h: 220, r: [95, 45]}, {n: 'center', x: 1010, y: 330, h: 190, r: [110, 45]},
  {n: 'plant', x: 1300, y: 430, h: 230, r: [75, 45]}, {n: 'cottage', x: 330, y: 800, h: 180, r: [70, 40]},
  {n: 'fountain', x: 780, y: 600, h: 120, r: [68, 42]}, {n: 'gate', x: 1470, y: 590, h: 150, r: [60, 24]},
  {n: 'lantern', x: 580, y: 440, h: 100, r: [10, 8]}, {n: 'lantern', x: 980, y: 440, h: 100, r: [10, 8]},
  {n: 'lantern', x: 580, y: 730, h: 100, r: [10, 8]}, {n: 'lantern', x: 980, y: 730, h: 100, r: [10, 8]}];
const tree = (x, y) => props.push({n: 'tree', x, y, h: 120, r: [24, 14]});
for (let x = 40; x < MAP.w; x += 80) { tree(x, 110); tree(x, 985); }
for (let y = 190; y < 960; y += 80) { tree(40, y); tree(1560, y); }
[[200, 380], [190, 640], [520, 900], [700, 250], [800, 210], [1120, 760], [1200, 690], [1330, 880], [1380, 780]].forEach(p => tree(...p));
const vega = {x: 660, y: 520}, gate = {x: 1470, y: 590}, spawn = {x: 720, y: 690};
const solid = (x, y) => x < 60 || x > MAP.w - 60 || y < 120 || y > MAP.h - 30 ||
  (Math.abs(x - vega.x) < 24 && Math.abs(y - vega.y) < 14) ||
  props.some(p => Math.abs(x - p.x) < p.r[0] + 12 && y > p.y - p.r[1] * 2 - 4 && y < p.y + 8);

// The ground is drawn once and reused.
const ground = document.createElement('canvas'); ground.width = MAP.w; ground.height = MAP.h;
function paintGround() {
  const g = ground.getContext('2d'); let s = 7; const rnd = () => (s = s * 16807 % 2147483647) / 2147483647;
  g.fillStyle = '#4fae4b'; g.fillRect(0, 0, MAP.w, MAP.h);
  for (let i = 0; i < 2600; i++) { g.fillStyle = rnd() < .5 ? '#46a044' : '#63c25c'; g.fillRect(rnd() * 400 * 4 | 0, rnd() * 250 * 4 | 0, 4, 8); }
  const stone = (x, y, w, h) => {
    g.fillStyle = '#8f8a80'; g.fillRect(x - 4, y - 4, w + 8, h + 8);
    for (let j = 0; j < h; j += 20) for (let i = -(j / 20 % 2) * 20; i < w; i += 40) {
      const a = Math.max(0, i), b = Math.min(w, i + 38);
      g.fillStyle = ['#d3cabb', '#c9bfaf', '#dbd3c5'][rnd() * 3 | 0]; g.fillRect(x + a, y + j, b - a, 18);
    }
  };
  stone(1000, 560, 500, 80); stone(700, 360, 80, 80); stone(420, 360, 60, 120); stone(420, 460, 160, 60); stone(560, 440, 440, 300);
}

// ---- State ----
const S = {mode: 'title', t: 0, hearts: 3, met: false, hurt: 0, shake: 0, you: 100, boss: 100, qi: 0, lunge: 0, hit: 0};
const P = {x: spawn.x, y: spawn.y, flip: false, walk: false}, trail = [];
let prisms = [], wisps = [];
const keys = new Set();
function reset() {
  Object.assign(S, {mode: 'walk', hearts: 3, met: false, hurt: 0, shake: 0});
  Object.assign(P, {...spawn, flip: false, walk: false}); trail.length = 0; keys.clear();
  prisms = [[250, 540], [620, 870], [1260, 800]].map(([x, y]) => ({x, y, got: false}));
  wisps = [[250, 470, 90], [700, 860, 110], [1240, 860, 90]].map(([x, y, r], i) => ({x, y, hx: x, hy: y, r, a: i * 2}));
  hud();
}
const got = () => prisms.filter(p => p.got).length;
function target() {
  if (!S.met) return vega;
  const left = prisms.filter(p => !p.got);
  return left.length ? left.reduce((a, b) => Math.hypot(a.x - P.x, a.y - P.y) < Math.hypot(b.x - P.x, b.y - P.y) ? a : b) : gate;
}
function hud() {
  $('hearts').textContent = '♥'.repeat(S.hearts) + '♡'.repeat(3 - S.hearts);
  $('prisms').textContent = `Prisms ${got()}/3`;
  $('goal').textContent = !S.met ? 'Talk to Professor Vega' : got() < 3 ? 'Find the prisms, dodge the wisps' : 'Open the gate on the right';
}
function show(mode) {
  S.mode = mode;
  const walking = mode === 'walk';
  $('hud').hidden = !(walking || mode === 'talk'); $('title').hidden = mode !== 'title'; $('dialog').hidden = mode !== 'talk';
  $('battle').hidden = $('bars').hidden = mode !== 'battle'; $('end').hidden = mode !== 'end';
  $('pad').hidden = $('act').hidden = !(coarse && walking);
  if (!walking) keys.clear();
}

// ---- Sound ----
let audio, muted = false;
function beep(notes, type = 'square') {
  if (muted) return;
  audio = audio || new (window.AudioContext || window.webkitAudioContext)();
  notes.forEach((f, i) => {
    const o = audio.createOscillator(), g = audio.createGain(), t = audio.currentTime + i * .09;
    o.type = type; o.frequency.value = f; g.gain.setValueAtTime(.05, t); g.gain.exponentialRampToValueAtTime(.001, t + .12);
    o.connect(g).connect(audio.destination); o.start(t); o.stop(t + .13);
  });
}
$('mute').onclick = () => { muted = !muted; $('mute').textContent = muted ? 'Sound off' : 'Sound on'; $('mute').setAttribute('aria-pressed', muted); $('mute').blur(); };

// ---- Dialogue ----
let talk = null;
function say(lines, done) { talk = {lines, i: 0, n: 0, done}; show('talk'); drawLine(); }
function drawLine() { const [who, text] = talk.lines[talk.i]; $('who').textContent = who; $('line').textContent = text.slice(0, talk.n); }
function nextLine() {
  const full = talk.lines[talk.i][1].length;
  if (talk.n < full) { talk.n = full; drawLine(); return; }
  beep([520]);
  if (++talk.i < talk.lines.length) { talk.n = 0; drawLine(); } else { const d = talk.done; talk = null; show('walk'); hud(); if (d) d(); }
}
$('dialog').onclick = nextLine;

function act() {
  if (S.mode === 'talk') return nextLine();
  if (S.mode !== 'walk') return;
  const near = (o, d) => Math.hypot(o.x - P.x, o.y - P.y) < d;
  if (near(vega, 85)) {
    if (!S.met) say([['Professor Vega', 'There you are! Warden Overfit has locked the ML Plant.'],
      ['Professor Vega', 'Take Sproutbit with you. Find 3 Neural Prisms to open the gate.'],
      ['Professor Vega', 'And mind the wisps. They are pure Model Drift. You are safe on the plaza.']], () => { S.met = true; hud(); beep([523, 659, 784]); });
    else say([['Professor Vega', got() < 3 ? 'Follow the gold arrow. It points to the nearest prism.' : 'You have all three! The gate is at the end of the stone path.']]);
  } else if (near(gate, 125)) {
    if (S.met && got() === 3) say([['Warden Overfit', 'You dare? I score 99.8% on my training data!'], ['Sproutbit', '(quietly) And 51% on anything new.']], startBattle);
    else say([['Locked gate', S.met ? `Three empty sockets. You have ${got()} of 3 prisms.` : 'It is locked. Professor Vega might know more.']]);
  }
}

// ---- Battle ----
const QUESTIONS = [
  {q: 'He scores 99.8% on training data and 51% on new data. What is his problem?', a: ['He memorised the answers', 'He needs more epochs', 'He needs a bigger GPU']},
  {q: 'How do you prove it?', a: ['Test him on data he has never seen', 'Test him on the training data again', 'Ask him nicely']},
  {q: 'Pick the move that weakens overfitting.', a: ['Regularisation', 'Add 40 more layers', 'Train until the loss is zero']},
  {q: 'CODE STRIKE! Finish the line.', code: 'X_train, X_test = ________(X, test_size=0.2)', a: ['train_test_split', 'shuffle_and_hope', 'copy_paste']}];
let locked = false;
function startBattle() { Object.assign(S, {you: 100, boss: 100, qi: 0, lunge: 0, hit: 0}); show('battle'); bars(); ask(); }
function bars() {
  for (const [id, v] of [['hpYou', S.you], ['hpBoss', S.boss]]) { $(id).style.width = Math.max(0, v) + '%'; $(id).className = v <= 35 ? 'low' : ''; }
}
function ask() {
  const q = QUESTIONS[S.qi]; locked = false;
  $('q').textContent = q.q; $('code').hidden = !q.code; $('code').textContent = q.code || ''; $('answers').replaceChildren();
  const order = [0, 1, 2]; for (let i = 2; i > 0; i--) { const j = Math.random() * (i + 1) | 0; [order[i], order[j]] = [order[j], order[i]]; }
  order.forEach((k, i) => {
    const b = document.createElement('button'); b.type = 'button'; b.textContent = `${i + 1}. ${q.a[k]}`; b.dataset.ok = k === 0 ? '1' : '';
    b.onclick = () => answer(b, k === 0); $('answers').append(b);
  });
}
function answer(b, ok) {
  if (locked) return; locked = true; b.className = ok ? 'right' : 'wrong';
  if (ok) { S.boss -= 25; S.qi++; S.lunge = 1; $('q').textContent = 'Super effective!'; beep([440, 660, 880]); }
  else { S.you -= 34; S.hit = 1; $('q').textContent = 'Not this time. Overfit strikes back!'; beep([200, 140], 'sawtooth'); }
  if (!calm) S.shake = .35;
  bars();
  setTimeout(() => { if (S.boss <= 0) finish(true); else if (S.you <= 0) finish(false); else ask(); }, 1100);
}
function finish(won) {
  $('endTitle').textContent = won ? 'Boss defeated!' : 'Sproutbit fainted!';
  $('endText').textContent = won ? 'Warden Overfit met one new example and panicked. That was 1 boss. The full game has 7, plus creatures you catch by writing Python.'
    : 'You blacked out and woke up on Stack Overflow. The Warden is still gloating.';
  $('cta').hidden = $('ctaNote').hidden = !won;
  $('again').textContent = won ? 'Play the demo again' : 'Retry the boss'; $('again').onclick = won ? () => { reset(); show('walk'); } : startBattle;
  show('end'); beep(won ? [523, 659, 784, 1047] : [300, 240, 180]); $(won ? 'cta' : 'again').focus();
}

// ---- Input ----
const KEYMAP = {ArrowUp: 'up', KeyW: 'up', ArrowDown: 'down', KeyS: 'down', ArrowLeft: 'left', KeyA: 'left', ArrowRight: 'right', KeyD: 'right'};
addEventListener('keydown', e => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const k = KEYMAP[e.code];
  if (k) { if (S.mode === 'walk') { keys.add(k); e.preventDefault(); } return; }
  if (S.mode === 'battle' && /^(Digit|Numpad)[123]$/.test(e.code)) { const b = $('answers').children[e.code.slice(-1) - 1]; if (b) b.click(); return; }
  if (['KeyE', 'Space', 'Enter'].includes(e.code) && (S.mode === 'walk' || S.mode === 'talk') && !e.target.closest('button,a')) { e.preventDefault(); if (!e.repeat) act(); }
});
addEventListener('keyup', e => keys.delete(KEYMAP[e.code]));
addEventListener('blur', () => keys.clear());
document.querySelectorAll('#pad button').forEach(b => {
  const k = b.dataset.k;
  b.onpointerdown = e => { e.preventDefault(); b.setPointerCapture(e.pointerId); keys.add(k); };
  b.onpointerup = b.onpointercancel = b.onlostpointercapture = () => keys.delete(k);
});
$('act').onclick = act;
$('start').onclick = () => { $('start').blur(); reset(); show('walk'); beep([392, 523, 659]); };

// ---- Simulation ----
function update(dt) {
  S.t += dt; S.shake = Math.max(0, S.shake - dt); S.lunge = Math.max(0, S.lunge - dt * 2); S.hit = Math.max(0, S.hit - dt * 2);
  if (S.mode === 'talk' && talk.n < talk.lines[talk.i][1].length) { talk.n = Math.min(talk.lines[talk.i][1].length, talk.n + Math.ceil(dt * 50)); drawLine(); }
  if (S.mode !== 'walk') { P.walk = false; return; }
  let dx = keys.has('right') - keys.has('left'), dy = keys.has('down') - keys.has('up');
  P.walk = !!(dx || dy);
  if (P.walk) {
    const s = 220 * dt / Math.hypot(dx, dy); dx *= s; dy *= s;
    if (!solid(P.x + dx, P.y)) P.x += dx;
    if (!solid(P.x, P.y + dy)) P.y += dy;
    if (dx) P.flip = dx < 0;
    trail.push({x: P.x, y: P.y, flip: P.flip}); if (trail.length > 400) trail.shift();
  }
  if (!S.met) return;
  for (const p of prisms) if (!p.got && Math.hypot(p.x - P.x, p.y - P.y) < 42) { p.got = true; hud(); beep([660, 880, 1320]); }
  S.hurt = Math.max(0, S.hurt - dt);
  const safe = P.x > 556 && P.x < 1004 && P.y > 436 && P.y < 744; // wisps never attack on the plaza
  for (const w of wisps) {
    w.a += dt; const home = !safe && Math.hypot(P.x - w.hx, P.y - w.hy) < 230;
    const gx = home && !S.hurt ? P.x : w.hx + Math.cos(w.a) * w.r, gy = home && !S.hurt ? P.y : w.hy + Math.sin(w.a) * w.r * .6;
    const d = Math.hypot(gx - w.x, gy - w.y) || 1, v = Math.min(d, 115 * dt); w.x += (gx - w.x) / d * v; w.y += (gy - w.y) / d * v;
    if (!safe && !S.hurt && Math.hypot(w.x - P.x, w.y - P.y) < 30) {
      S.hurt = 1.8; S.hearts--; if (!calm) S.shake = .3; beep([220, 150], 'sawtooth');
      if (S.hearts <= 0) { S.hearts = 3; Object.assign(P, spawn); trail.length = 0; say([['Professor Vega', 'Easy there! I patched you up. You keep the prisms you found.']]); }
      hud(); break;
    }
  }
}

// ---- Drawing ----
let W = 0, H = 0;
function resize() { const d = Math.min(2, devicePixelRatio || 1); W = innerWidth; H = innerHeight; canvas.width = W * d; canvas.height = H * d; ctx.setTransform(d, 0, 0, d, 0, 0); }
addEventListener('resize', resize);
function drawWorld() {
  const z = Math.max(W / MAP.w, H / MAP.h, Math.min(1.5, Math.max(.8, H / 620)));
  const cx = Math.min(Math.max(P.x - W / z / 2, 0), MAP.w - W / z), cy = Math.min(Math.max(P.y - 40 - H / z / 2, 0), MAP.h - H / z);
  ctx.save(); ctx.scale(z, z); ctx.translate(-cx, -cy); ctx.drawImage(ground, 0, 0);
  const shadow = (x, y, r) => { ctx.fillStyle = '#0003'; ctx.beginPath(); ctx.ellipse(x, y - 2, r, r * .35, 0, 0, 7); ctx.fill(); };
  const items = props.map(p => ({y: p.y, d: () => { shadow(p.x, p.y - p.r[1] * .4, p.r[0] * 1.1); sprite(p.n, p.x, p.y, p.h); }}));
  items.push({y: vega.y, d: () => {
    shadow(vega.x, vega.y, 20); sprite('vega', vega.x, vega.y, 84, {t: S.t, fps: 4});
    if (!S.met) { ctx.fillStyle = '#fbc83c'; ctx.font = '22px P, monospace'; ctx.textAlign = 'center'; ctx.fillText('!', vega.x, vega.y - 94 + Math.sin(S.t * 5) * 4); }
  }});
  if (S.met) {
    for (const p of prisms) if (!p.got) items.push({y: p.y, d: () => { shadow(p.x, p.y, 16); sprite('prism', p.x, p.y - 6 + Math.sin(S.t * 3 + p.x) * 5, 52); }});
    for (const w of wisps) items.push({y: w.y, d: () => { shadow(w.x, w.y, 16); sprite('wisp', w.x, w.y - 8 + Math.sin(S.t * 4 + w.hx) * 4, 74, {alpha: .88}); }});
    const f = trail[Math.max(0, trail.length - 20)] || {x: P.x - 50, y: P.y + 2, flip: P.flip};
    items.push({y: f.y - 1, d: () => { shadow(f.x, f.y, 20); sprite(P.walk ? 'sprout_walk' : 'sprout_idle', f.x, f.y, 50, {t: S.t, flip: f.flip, fps: 10}); }});
  }
  items.push({y: P.y, d: () => {
    shadow(P.x, P.y, 20);
    sprite(P.walk ? 'aria_walk' : 'aria_idle', P.x, P.y, 84, {t: S.t, flip: P.flip, fps: P.walk ? 12 : 5, alpha: S.hurt && S.t * 10 % 2 < 1 ? .4 : 1});
  }});
  items.sort((a, b) => a.y - b.y).forEach(i => i.d());
  if (S.mode === 'walk') {
    const g = target(), a = Math.atan2(g.y - P.y, g.x - P.x);
    if (Math.hypot(g.x - P.x, g.y - P.y) > 110) {
      ctx.save(); ctx.translate(P.x + Math.cos(a) * 74, P.y - 40 + Math.sin(a) * 74); ctx.rotate(a);
      ctx.fillStyle = '#fbc83c'; ctx.strokeStyle = '#0b1428'; ctx.lineWidth = 3; ctx.beginPath(); ctx.moveTo(14, 0); ctx.lineTo(-8, -10); ctx.lineTo(-8, 10); ctx.closePath(); ctx.stroke(); ctx.fill(); ctx.restore();
    } else if (g === vega || g === gate) {
      ctx.font = '12px P, monospace'; ctx.textAlign = 'center'; ctx.lineWidth = 5; ctx.strokeStyle = '#0b1428'; ctx.fillStyle = '#fff';
      const label = (coarse ? 'ACT' : 'E') + (g === vega ? ': talk' : ': open'); ctx.strokeText(label, P.x, P.y + 24); ctx.fillText(label, P.x, P.y + 24);
    }
  }
  ctx.restore();
}
function drawBattle() {
  const floor = S.mode === 'battle' ? Math.max(H * .3, Math.min(H * .62, H - $('battle').offsetHeight - 34)) : H * .62;
  const k = Math.max(W / 1376, floor / 540), h = Math.min(floor * .62, W * .3);
  ctx.fillStyle = '#0b1428'; ctx.fillRect(0, 0, W, H);
  ctx.drawImage(art.arena, (W - 1376 * k) / 2, floor - 540 * k, 1376 * k, 768 * k);
  const go = Math.sin(S.lunge * Math.PI) * W * .18, back = Math.sin(S.hit * Math.PI) * W * .18;
  if (W > 560) sprite('aria_idle', W * .12, floor, h * .8, {t: S.t, fps: 5});
  sprite('sprout_idle', W * .28 + go, floor + 4, h * .58, {t: S.t, alpha: S.hit && S.t * 12 % 2 < 1 ? .4 : 1});
  if (S.boss > 0) sprite('overfit', W * .75 - back, floor + 4, h, {t: S.t, flip: true, alpha: S.lunge && S.t * 12 % 2 < 1 ? .4 : 1});
}
let last = 0;
function frame(now) {
  const dt = Math.min(.05, (now - last) / 1000 || 0); last = now; update(dt);
  ctx.save(); if (S.shake) ctx.translate((Math.random() - .5) * 12, (Math.random() - .5) * 12);
  if (S.mode === 'battle' || S.mode === 'end') drawBattle(); else drawWorld();
  ctx.restore(); requestAnimationFrame(frame);
}
resize(); paintGround(); reset(); show('title'); $('start').disabled = true;
loaded.then(() => { $('start').disabled = false; requestAnimationFrame(frame); })
  .catch(e => { $('start').textContent = 'Could not load the art. Please refresh.'; console.error(e); });
