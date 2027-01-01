"use strict";
// Clicks here react at once and stay on this page. Saving one for everyone goes through a GitHub issue,
// which play/playground.py answers. BOSSES and the damage match that file.
const REPO = "Vignex-tech/Vignex-tech";
const BOSSES = [["Flaky Test", "I passed on your machine.", "test"], ["Spaghetti Code", "Touch one line. I dare you.", "refactor"],
  ["Memory Leak", "I only need a little more RAM.", "restart"], ["Model Drift", "I was accurate in June.", "test"]];
const COLORS = ["#f87171", "#fbc83c", "#34d399", "#c4b5fd"];
const SHAPE = "M0 -74C44 -78 72 -44 70 0C68 26 78 52 62 70L44 54L26 72L8 54L-10 72L-28 54L-46 70L-62 52C-74 30 -68 10 -70 -6C-72 -46 -42 -72 0 -74Z";
const TITLES = { test: "play: boss test", refactor: "play: boss refactor", restart: "play: boss restart", feed: "play: pet feed", pat: "play: pet pat" };
const STRONG = ["Ow! That's my one weakness!", "Who told you about that?!", "Stop! I'll be good!"];
const WEAK = ["Is that all you've got?", "That tickles.", "Nice try. Pick something else."];
const PATS = ["Beep boop! Again!", "My circuits are warm.", "You have good hands.", "Best visitor today. Don't tell the others.", "Purr.exe is running."];
const FEEDS = ["Crunch! Tastes like lithium.", "Nom. Is that AA? Fancy.", "Full power!", "One more and I can fly. Probably."];

const $ = (id) => document.getElementById(id), pick = (a) => a[Math.floor(Math.random() * a.length)], roll = (a, b) => a + Math.floor(Math.random() * (b - a + 1));
let state = { boss: { n: 0, hp: 100, max: 100, fighters: [] }, pet: { xp: 0, meals: 0, pats: 0, last: "" } };
let hp = 100, extraXp = 0, pats = [], busy = false, polling = 0;

function add(stage, cls, text, style = {}) {
  const el = document.createElement("span");
  el.className = cls; el.textContent = text;
  for (const [k, v] of Object.entries(style)) el.style.setProperty(k, v);
  $(stage).append(el); setTimeout(() => el.remove(), 1300);
}
function play(el, cls, ms) { el.classList.remove(cls); void el.getBoundingClientRect(); el.classList.add(cls); setTimeout(() => el.classList.remove(cls), ms); }

function draw() {
  const b = state.boss, [name] = BOSSES[b.n % 4], p = state.pet, xp = p.xp + extraXp, level = Math.floor(Math.sqrt(xp / 10)) + 1, low = 10 * (level - 1) ** 2, high = 10 * level ** 2;
  $("bossName").textContent = name;
  for (const id of ["body", "g1", "g2"]) $(id).setAttribute("d", SHAPE);
  $("body").style.fill = COLORS[b.n % 4];
  $("hp").style.width = 100 * hp / b.max + "%"; $("hp").style.background = hp / b.max > .35 ? "" : "#f87171"; $("hpText").textContent = `${hp} / ${b.max} HP`;
  $("bossShared").textContent = `On the profile: ${b.hp} of ${b.max} HP left. ` + (b.fighters.length ? `Fighting: ${b.fighters.slice(-3).reverse().join(", ")}.` : "Nobody has hit it yet.");
  $("level").textContent = "Level " + level; $("xp").style.width = 100 * (xp - low) / (high - low) + "%"; $("xpText").textContent = `${xp} / ${high} XP`;
  $("petShared").textContent = `On the profile: ${p.pats} ${p.pats === 1 ? "pat" : "pats"} and ${p.meals} ${p.meals === 1 ? "battery" : "batteries"} so far.` + (p.last ? ` Last visitor: ${p.last}.` : "");
}

function offer(box, move) {
  const el = $(box), a = el.querySelector("a");
  a.href = `https://github.com/${REPO}/issues/new?title=${encodeURIComponent(TITLES[move])}&body=${encodeURIComponent("Press the green button and you're done. The bot answers here in about 15 seconds and closes this for you.")}`;
  if (!polling) el.querySelector("p").textContent = "Optional. It opens GitHub: press the green button there, then come back here.";
  a.onclick = () => watch(box); el.hidden = false;
}

function attack(move) {
  if (busy || hp <= 0) return;
  const strong = BOSSES[state.boss.n % 4][2] === move, hit = Math.min(hp, strong ? roll(14, 20) : roll(4, 9));
  hp -= hit; play($("bossStage").firstElementChild, "hit", 450);
  add("bossStage", "pop", "-" + hit, { left: 50 + roll(-16, 16) + "%", top: "38%", color: strong ? "#fbc83c" : "#fff", "--x": roll(-30, 30) + "px" });
  burst("bossStage", strong ? 14 : 6, COLORS[state.boss.n % 4]);
  $("bossSays").textContent = (strong ? "Super effective! " : "") + `“${pick(strong ? STRONG : WEAK)}”`;
  draw(); offer("bossSave", move);
  if (hp <= 0) win();
}
function win() {
  busy = true; $("blob").parentElement.classList.add("dead"); ["#fbc83c", "#22d3ee", "#34d399", "#c4b5fd"].forEach((c) => burst("bossStage", 16, c));
  $("bossSays").textContent = `🏆 You beat ${BOSSES[state.boss.n % 4][0]}! It's respawning already. Typical.`;
  setTimeout(() => { hp = state.boss.max; busy = false; $("blob").parentElement.classList.remove("dead"); draw(); }, 2600);
}
function burst(stage, n, color) {
  for (let i = 0; i < n; i++) add(stage, "bit", "", { left: "50%", top: "50%", background: color, "--x": roll(-170, 170) + "px", "--y": roll(-130, 130) + "px" });
}

function mood(cls, ms) { const bot = $("patch"); bot.classList.remove("happy", "dizzy"); bot.classList.add(cls); clearTimeout(mood.t); mood.t = setTimeout(() => bot.classList.remove(cls), ms); }
function pat() {
  const now = Date.now(); pats = pats.filter((t) => now - t < 3000).concat(now);
  if (pats.length >= 7) { pats = []; mood("dizzy", 2200); play($("patch"), "spin", 1000); $("petSays").textContent = "Whoa. Too many pats. Rebooting..."; return; }
  add("petStage", "rub", "👋"); mood("happy", 1600); play($("patch"), "wave", 1500); play($("bot"), "squish", 960);
  for (let i = 0; i < 4; i++) setTimeout(() => add("petStage", "pop", pick(["💙", "💜", "✨"]), { left: roll(30, 70) + "%", top: "40%", "--x": roll(-50, 50) + "px" }), i * 110);
  $("petSays").textContent = pick(PATS); offer("petSave", "pat");
}
function feed() {
  add("petStage", "fly", "🔋"); offer("petSave", "feed");
  setTimeout(() => { extraXp += 2; mood("happy", 1600); play($("patch"), "hop", 1000); add("petStage", "pop", "+2 XP", { left: "50%", top: "30%", color: "#34d399" }); burst("petStage", 8, "#fbc83c"); $("petSays").textContent = pick(FEEDS); draw(); }, 600);
}

async function load(fresh) {
  const url = fresh ? `https://api.github.com/repos/${REPO}/contents/play/state.json?t=${Date.now()}` : `https://raw.githubusercontent.com/${REPO}/main/play/state.json`;
  const r = await fetch(url, fresh ? { headers: { Accept: "application/vnd.github.raw+json" } } : {});
  if (!r.ok) throw new Error(r.status);
  return r.json();
}
// After a visitor leaves to press the green button, wait for the bot's update and show it landing here.
async function watch(box) {
  const note = $(box).querySelector("p"), mark = (s) => JSON.stringify(box === "bossSave" ? [s.boss.n, s.boss.hp] : [s.pet.pats, s.pet.meals]), id = ++polling;
  note.textContent = "Waiting for your move... press the green button on GitHub, then look here.";
  let before; try { before = mark(await load(true)); } catch { before = mark(state); }
  for (let i = 0; i < 20; i++) {
    await new Promise((r) => setTimeout(r, 9000));
    if (id !== polling) return;
    try {
      const now = await load(true);
      if (mark(now) === before) continue;
      const died = now.boss.n !== state.boss.n;
      state = now; hp = now.boss.hp; extraXp = 0; draw(); play($(box).closest(".card"), "flash", 2500); polling = 0;
      note.textContent = box === "bossSave" ? (died ? "🏆 The shared boss just went down, and a new one is here!" : `✅ Saved! The shared boss is now at ${hp} HP.`) : "✅ Saved! The real Patch felt that.";
      return;
    } catch { break; }
  }
  if (id === polling) { polling = 0; note.textContent = "Nothing new yet. If you pressed the green button, the bot's answer is on your GitHub issue."; }
}

function act(move) { if (move === "pat") pat(); else if (move === "feed") feed(); else if (move in TITLES) attack(move); }
document.querySelectorAll("[data-do]").forEach((b) => b.addEventListener("click", () => act(b.dataset.do)));
$("patch").addEventListener("click", pat);
$("patch").addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pat(); } });
addEventListener("pointermove", (e) => {
  for (const [id, svg, reach] of [["eyesOpen", $("patch"), 5], ["bossEyes", $("bossStage").firstElementChild, 6]]) {
    const r = svg.getBoundingClientRect(), x = e.clientX - r.x - r.width / 2, y = e.clientY - r.y - r.height / 2, d = Math.hypot(x, y) || 1, k = Math.min(1, d / 120) * reach;
    $(id).setAttribute("transform", `translate(${x / d * k} ${y / d * k})`);
  }
});
// A link such as play/#feed plays that move as soon as the page opens.
function fromLink() {
  const move = location.hash.slice(1); if (!Object.hasOwn(TITLES, move)) return;
  $(move === "pat" || move === "feed" ? "pet" : "boss").scrollIntoView({ block: "center" }); setTimeout(() => act(move), 700);
}
addEventListener("hashchange", fromLink);
draw(); $("bossSays").textContent = `“${BOSSES[0][1]}”`;
load(false).then((s) => { state = s; hp = s.boss.hp; draw(); $("bossSays").textContent = `“${BOSSES[s.boss.n % 4][1]}”`; }).catch(() => {}).finally(fromLink);
