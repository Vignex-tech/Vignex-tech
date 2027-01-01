"""Runs the playground on my profile: the community boss, the robot, the commit city and the cards for new repos.

Visitors play on docs/play, and can save a move for everyone by opening an issue with a fixed title.
Each run reads the recent "play:" issues, also ones the player already closed, updates state.json, redraws the pictures and writes the replies. Only the exact titles in MOVES
do anything, and nothing a visitor types is ever executed or shown.

New public repos get a card by themselves. Forks, archived and empty repos are skipped, and so is any repo with
the topic "hide-from-profile" or one the README already links to. The card text is the repo's description.

  python play/playground.py update   apply moves and redraw
  python play/playground.py reply    answer and close the issues handled by "update"
"""
import calendar
import datetime
import html
import json
import math
import os
import random
import re
import sys
import textwrap
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE, REPLIES, OUT = ROOT / "play/state.json", ROOT / "play/.replies.json", ROOT / "assets/play"
OWNER, REPO = "Vignex-tech", "Vignex-tech/Vignex-tech"
README = ROOT / "README.md"
START, END = "<!-- new-repos:start -->", "<!-- new-repos:end -->"
NEW_SINCE, MAX_NEW = "2027-01-01", 4  # repos created from this day on get a card, newest first
COOLDOWN = 10 * 60  # seconds between two moves of the same kind by one person

MOVES = {
    "play: boss test": ("boss", "test"), "play: boss refactor": ("boss", "refactor"),
    "play: boss restart": ("boss", "restart"), "play: pet feed": ("pet", "feed"), "play: pet pat": ("pet", "pat"),
}
MOVE_NAMES = {"test": "Write a test", "refactor": "Refactor", "restart": "Turn it off and on"}
BOSSES = [  # name, what it says, the move that hurts it most
    ("Flaky Test", "I passed on your machine.", "test"),
    ("Spaghetti Code", "Touch one line. I dare you.", "refactor"),
    ("Memory Leak", "I only need a little more RAM.", "restart"),
    ("Model Drift", "I was accurate in June.", "test"),
]
BG, LINE, TXT, DIM = "#0b1428", "#26365c", "#f0f6ff", "#9fb2d4"
CYAN, GOLD, RED, GREEN, PURPLE = "#22d3ee", "#fbc83c", "#f87171", "#34d399", "#c4b5fd"


# ---- GitHub ----
def api(method, path, body=None):
    req = urllib.request.Request("https://api.github.com" + path, method=method,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def new_moves(done):
    """Moves to play or answer, oldest first. People often close their own issue, and that move counts too."""
    issues = api("GET", f"/repos/{REPO}/issues?state=all&sort=created&direction=desc&per_page=100")
    return [(i["number"], i["title"].strip().lower(), i["user"]["login"],
             calendar.timegm(time.strptime(i["created_at"], "%Y-%m-%dT%H:%M:%SZ"))) for i in reversed(issues)
            if "pull_request" not in i and i["title"].strip().lower() in MOVES
            and (i["state"] == "open" or i["number"] not in done)]


def commit_weeks():
    query = ("query($u:String!){user(login:$u){contributionsCollection{contributionCalendar"
             "{totalContributions weeks{contributionDays{contributionCount date}}}}}}")
    cal = api("POST", "/graphql", {"query": query, "variables": {"u": OWNER}})
    cal = cal["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = [w["contributionDays"] for w in cal["weeks"]]
    return cal["totalContributions"], [[d["contributionCount"] for d in w] for w in weeks], datetime.date.fromisoformat(weeks[-1][-1]["date"])


def new_repos(readme):
    """Public repos that should get a card. Private repos are never in this list."""
    handmade = readme.split(START)[0] + readme.split(END)[1]
    linked = {n.lower() for n in re.findall(rf"github\.com/{OWNER}/([\w.-]+)", handmade)}
    found = []
    for r in api("GET", f"/users/{OWNER}/repos?type=owner&sort=created&direction=desc&per_page=100"):
        if (r["private"] or r["fork"] or r["archived"] or not r["language"] or r["created_at"] < NEW_SINCE
                or r["name"].lower() in linked or "hide-from-profile" in r.get("topics", [])
                or not re.fullmatch(r"[\w.-]{1,100}", r["name"])):
            continue
        found.append(r)
    for r in found[:MAX_NEW]:
        sizes = api("GET", f"/repos/{OWNER}/{r['name']}/languages")
        r["stack"] = sorted(sizes, key=sizes.get, reverse=True)[:4] or [r["language"]]
    return found[:MAX_NEW]


# ---- Rules ----
def new_state():
    return {"boss": {"n": 0, "hp": 100, "max": 100, "fighters": []}, "wins": [],
            "pet": {"xp": 0, "meals": 0, "pats": 0, "last": ""}, "seen": {}, "done": []}


def play(state, title, user, now):
    """Applies one move and returns the reply."""
    kind, move = MOVES[title]
    if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", user):
        return "Sorry, that account can't play."
    key = f"{kind}:{user}"
    wait = COOLDOWN - (now - state["seen"].get(key, 0))
    if wait > 0:
        return f"Easy, champion! You can do that again in {math.ceil(wait / 60)} min."
    state["seen"][key] = now
    if kind == "pet":
        pet = state["pet"]
        pet["last"] = user
        if move == "pat":
            pet["pats"] += 1
            return "Beep boop! Patch liked that. 💙"
        pet["meals"] += 1
        return "Crunch! Patch ate the battery and gained 2 XP. 🔋"
    boss = state["boss"]
    name, _, weak = BOSSES[boss["n"] % len(BOSSES)]
    strong = move == weak
    hit = min(boss["hp"], random.randint(14, 20) if strong else random.randint(4, 9))
    boss["hp"] -= hit
    boss["fighters"] = [f for f in boss["fighters"] if f != user] + [user]
    text = f"**{MOVE_NAMES[move]}** hits {name} for {hit}. " + ("It's super effective! " if strong else "")
    if boss["hp"] > 0:
        return text + f"{boss['hp']} of {boss['max']} HP left. Every visitor shares this fight, so send a friend."
    state["wins"] = (state["wins"] + [{"boss": name, "by": user, "team": len(boss["fighters"])}])[-20:]
    size = min(300, boss["max"] + 25)
    state["boss"] = {"n": boss["n"] + 1, "hp": size, "max": size, "fighters": []}
    return text + f"**{name} is down, and you landed the last hit!** 🏆 A new boss has arrived."


# ---- Drawing ----
SANS = 'font-family="Segoe UI,Helvetica,Arial,sans-serif"'
MONO = 'font-family="ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"'
CALM = "@media(prefers-reduced-motion:reduce){*{animation:none!important}}"


def text(x, y, s, size=14, fill=TXT, weight=400, anchor="start", font=SANS):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" '
            f'text-anchor="{anchor}" {font}>{s}</text>')


def svg(w, h, title, css, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img"><title>{title}</title>'
            f"<style>{css}{CALM}</style>{body}</svg>\n")


def streaks(days):
    """Current and longest run of days with commits. Today only counts once it has one."""
    longest = run = 0
    for d in days:
        run = run + 1 if d else 0
        longest = max(longest, run)
    current = 0
    for d in reversed(days if days[-1] else days[:-1]):
        if not d:
            break
        current += 1
    return current, longest


def patch_figure(pet, idle_days):
    """Patch himself, drawn around x 140 to 280 and y 10 to 153. Returns level, XP goals, mood line, picture and CSS."""
    level = int(math.sqrt(pet["xp"] / 10)) + 1
    low, high = 10 * (level - 1) ** 2, 10 * level ** 2
    mood, line = (("happy", "Full of fresh commits!") if idle_days <= 2 else ("sleepy", "Waiting for a commit...")
                  if idle_days <= 6 else ("hungry", "So hungry. Please feed me."))
    shiny = "".join(f'<ellipse cx="{x}" cy="70" rx="11" ry="13" fill="{CYAN}"/><circle cx="{x + 4}" cy="64" r="4.5" fill="#fff"/><circle cx="{x - 4}" cy="76" r="2.2" fill="#fff"/>' for x in (186, 234))
    smile = f'<path d="M203 84q3.5 5 7 0q3.5 5 7 0" fill="none" stroke="{CYAN}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
    face = {"happy": f'<g class="o"><g class="e">{shiny}</g>{smile}</g><g class="y"><path d="M175 74q11 -16 22 0M223 74q11 -16 22 0" fill="none" stroke="{CYAN}" stroke-width="5" stroke-linecap="round"/><path d="M202 82H218Q217 93 210 93Q203 93 202 82Z" fill="#fb7185"/></g>',
            "sleepy": f'<path d="M176 70q10 9 20 0M224 70q10 9 20 0" fill="none" stroke="{CYAN}" stroke-width="4.5" stroke-linecap="round"/><ellipse class="h" cx="210" cy="86" rx="4" ry="5" fill="{CYAN}"/>' + "".join(f'<g class="z" style="animation-delay:-{i * 1.3:.1f}s">{text(268, 40, "z", 15 + i * 3, DIM, 700)}</g>' for i in range(3)),
            "hungry": f'<g class="e">{shiny}</g><path d="M203 89q7 -7 14 0" fill="none" stroke="{CYAN}" stroke-width="3" stroke-linecap="round"/><path class="tear" d="M247 78q5 7 0 10q-5 -3 0 -10Z" fill="#93c5fd"/>'}[mood]
    jet = (f'<g class="j"><path d="M191 137L197 153L203 137Z" fill="{GOLD}"/><path d="M217 137L223 153L229 137Z" fill="{GOLD}"/></g>' if level >= 5 else
           '<ellipse cx="198" cy="140" rx="9" ry="6" fill="#8fa3cc"/><ellipse cx="222" cy="140" rx="9" ry="6" fill="#8fa3cc"/>')
    crown = (f'<path d="M190 36L194 19L204 29L210 15L216 29L226 19L230 36Z" fill="{GOLD}"/>' if level >= 10 else
             '<path d="M210 36q-5 -8 0 -14" fill="none" stroke="#8fa3cc" stroke-width="4" stroke-linecap="round"/><path class="a" d="M210 25l-7.5 -7.5a4.6 4.6 0 0 1 7.5 -5.5a4.6 4.6 0 0 1 7.5 5.5Z" fill="#fb7185"/>')
    body = (f'<g class="f">{jet}{crown}<ellipse class="arm" cx="180" cy="116" rx="7" ry="12" fill="#b9c8ea" transform="rotate(38 180 116)"/><ellipse cx="240" cy="116" rx="7" ry="12" fill="#b9c8ea" transform="rotate(-38 240 116)"/>'
            f'<rect x="185" y="98" width="50" height="43" rx="20" fill="#d3def5"/><path class="h" d="M210 129l-8 -8a5 5 0 0 1 8 -6a5 5 0 0 1 8 6Z" fill="#fb7185"/>'
            f'<rect x="140" y="56" width="18" height="30" rx="9" fill="#8fa3cc"/><rect x="262" y="56" width="18" height="30" rx="9" fill="#8fa3cc"/><rect x="149" y="34" width="122" height="74" rx="35" fill="#eef3ff"/><path d="M172 42q12 -5 28 -4" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round"/>'
            f'<rect x="160" y="45" width="100" height="53" rx="26" fill="{BG}"/><ellipse cx="173" cy="88" rx="7" ry="4" fill="#fb7185" opacity=".75"/><ellipse cx="247" cy="88" rx="7" ry="4" fill="#fb7185" opacity=".75"/>{face}</g>')
    css = (".tap{animation:tap 1.4s ease-in-out infinite alternate}@keyframes tap{to{opacity:.7}}.f{animation:f 3s ease-in-out infinite alternate}@keyframes f{to{transform:translateY(-7px)}}.e{transform-origin:210px 70px;animation:e 4s infinite}"
           "@keyframes e{0%,94%,100%{transform:none}97%{transform:scaleY(.1)}}.a{transform-origin:210px 20px;animation:a 1.2s infinite}@keyframes a{50%{transform:scale(1.25)}}"
           ".arm{transform-origin:185px 108px;animation:m .45s ease-in-out infinite alternate}@keyframes m{from{transform:translate(-9px,6px) rotate(35deg)}to{transform:translate(-15px,4px) rotate(85deg)}}"
           ".c{animation:c 5.2s linear infinite}@keyframes c{0%{transform:none;opacity:0}15%{opacity:.9}100%{transform:translateY(145px) rotate(0);opacity:0}}"
           ".o{animation:o 7s infinite}@keyframes o{0%,68%,92%,100%{opacity:1}70%,90%{opacity:0}}.y{animation:y 7s infinite}@keyframes y{0%,68%,92%,100%{opacity:0}70%,90%{opacity:1}}.z{animation:z 3.9s linear infinite}@keyframes z{0%{opacity:0}30%{opacity:1}100%{opacity:0;transform:translate(16px,-26px)}}.tear{animation:tr 2.4s ease-in infinite}@keyframes tr{70%{opacity:1}100%{opacity:0;transform:translateY(14px)}}"
           ".h{transform-box:fill-box;transform-origin:center;animation:h 1s infinite}@keyframes h{30%{transform:scale(1.2)}}.j{transform-origin:0 137px;animation:j .2s infinite alternate}@keyframes j{to{transform:scaleY(.7)}}"
           ".x{transform-origin:18px 0;animation:x 1.2s ease-out}@keyframes x{from{transform:scaleX(0)}}")
    css += "@media(prefers-reduced-motion:reduce){.y{display:none}}"
    return level, low, high, line, body, css


def streak_card(days, total, pet, idle_days, weeks, today, phone=False):
    """The streak, the last seven days, and a town where each week with commits is a building. Patch lives there."""
    current, longest = streaks(days)
    level, low, high, line, figure, css = patch_figure(pet, idle_days)
    w, h, ground, x0, count, pitch = (420, 506, 430, 14, 12, 33) if phone else (846, 348, 284, 300, 16, 33.4)
    weeks, rnd, labels = weeks[-count:], random.Random(4), ""
    size, px, py = (1.12, 96, 196) if phone else (1.36, 138, ground)
    body = (f'<defs><linearGradient id="s" x2="0" y2="1"><stop stop-color="#0b1030"/><stop offset=".62" stop-color="#2a1f55"/><stop offset="1" stop-color="#7a4166"/></linearGradient>'
            f'<clipPath id="c"><rect width="{w}" height="{h}" rx="18"/></clipPath></defs><g clip-path="url(#c)"><rect width="{w}" height="{h}" fill="url(#s)"/>')
    for _ in range(46):
        body += f'<rect class="t" style="animation-delay:-{rnd.random() * 4:.1f}s" x="{rnd.randint(0, w)}" y="{rnd.randint(0, int(ground * .6))}" width="2" height="2" fill="#fff"/>'
    body += f'<circle cx="{px}" cy="{py - 92 * size:.0f}" r="{84 * size:.0f}" fill="#fdf3c8" opacity=".1"/><circle cx="{px}" cy="{py - 92 * size:.0f}" r="{68 * size:.0f}" fill="#fdf3c8" opacity=".1"/>'
    # the town
    far = "".join(f'<rect x="{x}" y="{ground - t}" width="30" height="{t}"/>' for x, t in ((x, rnd.randint(24, 74)) for x in range(0 if phone else 262, w, 30)))
    body += f'<g fill="#3a2a63" opacity=".55">{far}</g>'
    for i, week in enumerate(weeks):
        x, lit, delay = x0 + i * pitch, sum(1 for d in week if d), f"{i * .05:.2f}"
        if not lit:  # a quiet week is a park
            kind = rnd.randint(0, 2)
            body += f'<g class="b" style="transform-origin:0 {ground}px;animation-delay:{delay}s">'
            if kind == 0:
                body += f'<rect x="{x + 12:.0f}" y="{ground - 16}" width="4" height="16" fill="#5b3f4f"/><circle cx="{x + 14:.0f}" cy="{ground - 24}" r="12" fill="#2f7d6b"/><circle cx="{x + 10:.0f}" cy="{ground - 28}" r="5" fill="#46a088"/>'
            elif kind == 1:
                body += f'<path d="M{x + 2:.0f} {ground - 6}L{x + 13:.0f} {ground - 38}L{x + 24:.0f} {ground - 6}Z" fill="#2a6f66"/><rect x="{x + 11:.0f}" y="{ground - 6}" width="4" height="6" fill="#5b3f4f"/>'
            else:
                body += f'<path d="M{x + 5:.0f} {ground}V{ground - 26}H{x + 12:.0f}" fill="none" stroke="#7f8fc0" stroke-width="2.5"/><circle cx="{x + 13:.0f}" cy="{ground - 23}" r="9" fill="{GOLD}" opacity=".25"/><circle cx="{x + 13:.0f}" cy="{ground - 23}" r="3.5" fill="{GOLD}"/><circle cx="{x + 21:.0f}" cy="{ground - 5}" r="7" fill="#2f7d6b"/>'
            body += "</g>"
            continue
        floors = (lit + 1) // 2
        tall = max(22 + floors * 17, min(140, 30 + 21 * math.log2(1 + sum(week))))
        top, gap, now = ground - tall, (tall - 20) / floors, i == len(weeks) - 1
        body += (f'<g class="b" style="transform-origin:0 {ground}px;animation-delay:{delay}s"><rect x="{x:.0f}" y="{top:.0f}" width="28" height="{tall:.0f}" rx="2" fill="{"#31468c" if now else "#22316b"}"/><rect x="{x:.0f}" y="{top:.0f}" width="28" height="5" rx="2" fill="{CYAN if now else "#4a5fa8"}"/>'
                 f'<rect x="{x + 10:.0f}" y="{ground - 10}" width="8" height="10" rx="1" fill="#0c1230"/>')
        for k in range(lit):  # one lit window for each day with commits
            wx, wy = x + (5 if k % 2 == 0 else 16), top + 11 + (k // 2) * gap
            body += f'<rect class="w" style="animation-delay:-{rnd.random() * 9:.1f}s" x="{wx:.0f}" y="{wy:.0f}" width="7" height="{min(11, gap - 5):.0f}" rx="1" fill="{GOLD}"/>'
        if tall > 120:
            body += f'<path d="M{x + 14:.0f} {top:.0f}V{top - 14:.0f}" stroke="#4a5fa8" stroke-width="2"/><circle class="t" cx="{x + 14:.0f}" cy="{top - 15:.0f}" r="2.5" fill="{RED}"/>'
        body += "</g>"
    month = ""
    for i, week in enumerate(weeks):  # name each month under the first week that reaches it
        later = sum(len(k) for k in weeks[i + 1:])
        name = (today - datetime.timedelta(days=later)).strftime("%b")
        if name != month:
            labels += text(f"{x0 + i * pitch + 14:.0f}", ground + 17, name, 13, TXT if name == today.strftime("%b") else DIM, 700, "middle")
        month = name
    lane, as_of = ground + 20, f"As of {today.day} {today:%b %Y}"
    note = "Each building is a week, each lit window a day with commits." + (" Quiet weeks are parks." if not phone else "")
    body += (f'<rect y="{ground}" width="{w}" height="{h - ground}" fill="#0a0e22"/><path d="M0 {ground + 1}H{w}" stroke="#4a5fa8" stroke-width="2"/>'
             f'<g class="car"><path d="M-44 {lane + 20}v-6q0 -3 3 -3h5l4 -6h13l5 6h4q4 0 4 4v5z" fill="{RED}"/><path d="M-30 {lane + 11}l3 -4h9l3 4z" fill="#bfe3ff"/><circle cx="-36" cy="{lane + 20}" r="3.5" fill="#333b5c"/><circle cx="-14" cy="{lane + 20}" r="3.5" fill="#333b5c"/><path d="M-5 {lane + 15}L24 {lane + 10}V{lane + 22}Z" fill="#fde68a" opacity=".45"/></g>'
             + labels + (text(200, 250, as_of, 13, DIM) if phone else text(20, h - 9, as_of, 12, DIM))
             + text(14 if phone else w - 14, h - 9, note, 12.5 if phone else 12, DIM, anchor="start" if phone else "end"))
    # Patch
    if phone:
        body += f'<ellipse cx="{px}" cy="{py + 2}" rx="44" ry="5" fill="#0a0e22" opacity=".6"/>'
    body += f'<g transform="translate({px - 210 * size:.1f} {py - 155 * size:.1f}) scale({size})">{figure}</g>'
    bar = 168 if phone else 226
    bx, by = (14, 222) if phone else (20, 26)
    part = max(.05, (pet["xp"] - low) / (high - low))
    body += (text(bx, by, "Patch", 19, TXT, 800) + text(bx + bar, by, f"Level {level}", 14, CYAN, 700, "end")
             + f'<rect x="{bx}" y="{by + 9}" width="{bar}" height="9" rx="4.5" fill="#141b3d"/><rect class="x" style="transform-origin:{bx}px 0" x="{bx}" y="{by + 9}" width="{bar * part:.0f}" height="9" rx="4.5" fill="{CYAN}"/>'
             + text(bx, by + 36, line if phone else f"Eats commits. {line}", 13, DIM))
    # streak
    fx, fy = (196, 20) if phone else (300, 14)
    fire = ('<path d="M44 22C50 36 64 42 62 58C61 70 53 76 44 76C35 76 26 70 26 58C26 50 32 46 34 38C38 42 40 44 40 48C45 42 46 32 44 22Z" fill="#fb923c"/>'
            f'<path d="M45 48C48 55 54 58 53 65C52 71 49 74 44 74C39 74 35 71 35 65C35 60 39 58 40 54C43 56 45 54 45 48Z" fill="{GOLD}"/>')
    big = 58 if current < 100 else 38
    after = fx + 64 + big * .57 * len(str(current))
    lively = 'class="fire"' if current else 'opacity=".25"'
    body += (f'<g transform="translate({fx - 32} {fy - 24}) scale(1.28)"><g {lively}>{fire}</g></g>' + text(fx + 58, fy + 53, f"{current}", big, "#fff", 800)
             + text(after, fy + 32, "day" if current == 1 else "days", 20, "#fb923c", 800) + text(after, fy + 52, "in a row", 16, TXT, 600))
    facts = ((longest, "best streak", GOLD), (total, "contributions this year", CYAN))
    for i, (n, label, color) in enumerate(facts):
        y = (fy + 92 + i * 30) if phone else (fy + 22 + i * 30)
        x = fx + 4 if phone else max(482, after + 78)
        body += f'<text x="{x}" y="{y}" font-size="{21}" fill="{color}" font-weight="800" {SANS}>{n:,}<tspan dx="7" font-size="13" font-weight="400" fill="{DIM}">{label}</tspan></text>'
    # the last seven days
    gap, r = (27, 11) if phone else (21.5, 9)
    dx, dy = (fx + 14, fy + 172) if phone else (702, fy + 24)
    last = days[-7:]
    for i, d in enumerate(last):
        x, day = dx + i * gap, "SMTWTFS"[(len(weeks[-1]) - len(last) + i) % 7]
        today = i == len(last) - 1
        body += (f'<circle cx="{x}" cy="{dy}" r="{r}" fill="{"#fb923c" if d else "#1b2450"}" stroke="{"#fff" if today else ("#fdba74" if d else "#3a4a86")}" stroke-width="{2 if today else 1.2}"/>'
                 + (f'<path d="M{x - 4} {dy}l3 3.4l5.4 -6.4" fill="none" stroke="{BG}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>' if d else "")
                 + text(x, dy + r + 15, day, 12, TXT if today else DIM, 700 if today else 400, "middle"))
    css = (css + ".t{animation:t 4s infinite}@keyframes t{50%{opacity:.15}}.b{animation:b .7s ease-out both}@keyframes b{from{transform:scaleY(0)}}.w{animation:w 9s infinite}@keyframes w{0%,92%,100%{opacity:1}95%{opacity:.3}}"
           ".fire{transform-origin:44px 76px;animation:fi .9s ease-in-out infinite alternate}@keyframes fi{from{transform:scale(1,.93)}to{transform:scale(.95,1.06) rotate(2deg)}}"
           f".car{{animation:car 13s linear infinite}}@keyframes car{{to{{transform:translateX({w + 80}px)}}}}")
    return svg(w, h, f"{current} day streak, best {longest}, {total} contributions this year. Patch the robot is level {level}.", css, body + "</g>")


def draw_boss(state):
    boss = state["boss"]
    name, quote, _ = BOSSES[boss["n"] % len(BOSSES)]
    color = [RED, GOLD, GREEN, PURPLE][boss["n"] % 4]
    part = boss["hp"] / boss["max"]
    team = ", ".join(boss["fighters"][-2:][::-1]) or "nobody yet"
    blob = "M0 -74C44 -78 72 -44 70 0C68 26 78 52 62 70L44 54L26 72L8 54L-10 72L-28 54L-46 70L-62 52C-74 30 -68 10 -70 -6C-72 -46 -42 -72 0 -74Z"
    grid = "".join(f'<path d="M{x} 0V160"/>' for x in range(0, 420, 24)) + "".join(f'<path d="M0 {y}H420"/>' for y in range(0, 160, 24))
    bits = "".join(f'<rect class="p" style="animation-delay:-{i * .7:.1f}s" x="{90 + i * 37 % 240}" y="{40 + i * 47 % 90}" width="{6 + i % 3 * 4}" height="5" fill="{color}"/>' for i in range(10))
    body = (f'<defs><clipPath id="c"><rect x="2" y="2" width="416" height="158" rx="14"/></clipPath><radialGradient id="g"><stop stop-color="{color}" stop-opacity=".4"/><stop offset="1" stop-color="{color}" stop-opacity="0"/></radialGradient></defs>'
            f'<rect x="1.5" y="1.5" width="417" height="271" rx="15" fill="{BG}" stroke="{color}" stroke-width="2"/><g clip-path="url(#c)"><rect width="420" height="160" fill="#0c1024"/><g stroke="#182044">{grid}</g><ellipse cx="210" cy="84" rx="150" ry="100" fill="url(#g)"/>{bits}'
            f'<g transform="translate(210 86) scale(.86)"><g class="b"><path class="g1" d="{blob}" fill="{CYAN}" opacity=".55"/><path class="g2" d="{blob}" fill="{RED}" opacity=".55"/><path d="{blob}" fill="{color}"/>'
            f'<path d="M-44 -30L-12 -18L-40 -4ZM44 -30L12 -18L40 -4Z" fill="{BG}"/><circle class="i" cx="-29" cy="-17" r="4" fill="#fff"/><circle class="i" cx="29" cy="-17" r="4" fill="#fff"/>'
            f'<path d="M-36 18L-24 30L-12 18L0 30L12 18L24 30L36 18V34L24 44L12 34L0 44L-12 34L-24 44L-36 34Z" fill="{BG}"/></g></g></g>'
            f'<g class="tap"><rect x="282" y="9" width="128" height="30" rx="8" fill="{GOLD}" stroke="#05080f" stroke-width="2.5"/>' + text(346, 29, "▶ FIGHT ME", 15, BG, 800, "middle") + f'</g><path d="M2 160H418" stroke="{LINE}"/>'
            + text(18, 190, name, 19, TXT, 700) + text(402, 190, "Community boss", 13, color, 700, "end") + text(18, 212, f"“{quote}”", 14, DIM)
            + f'<rect x="18" y="222" width="384" height="16" rx="8" fill="#1b2347"/><rect class="hp" x="18" y="222" width="{max(16, 384 * part):.0f}" height="16" rx="8" fill="{GREEN if part > .35 else RED}"/>'
            + text(18, 258, f'{boss["hp"]} / {boss["max"]} HP', 11.5, color, font=MONO) + text(402, 258, f"Fighting: {team}", 11.5, DIM, anchor="end", font=MONO))
    css = (".tap{animation:tap 1.4s ease-in-out infinite alternate}@keyframes tap{to{opacity:.75}}.b{animation:b 2.4s ease-in-out infinite alternate}@keyframes b{to{transform:translateY(-7px) scale(1.03)}}"
           ".g1{animation:q 3s steps(1) infinite}.g2{animation:q 3s steps(1) infinite reverse}@keyframes q{0%{transform:translate(0)}60%{transform:translate(7px,2px)}68%{transform:translate(-9px,-3px)}76%{transform:translate(5px,0)}84%{transform:none}}"
           ".p{animation:p 4s linear infinite}@keyframes p{0%{opacity:0;transform:translateY(20px)}40%{opacity:.8}to{opacity:0;transform:translateY(-40px)}}"
           ".i{animation:i 3s infinite}@keyframes i{0%,40%{transform:none}50%,90%{transform:translateX(-7px)}}.hp{transform-origin:18px 0;animation:h 1.2s ease-out}@keyframes h{from{transform:scaleX(0)}}")
    return svg(420, 274, f"Community boss: {name}, {boss['hp']} of {boss['max']} HP left", css, body)


def repo_art(repo, color):
    """Picks a moving picture that fits the repo: a network for AI, a phone for mobile, a page for web, else a terminal."""
    words = " ".join([repo["name"], repo["description"] or "", *repo.get("topics", [])]).lower()
    main, rnd = repo["stack"][0], random.Random(repo["name"])
    if main == "Jupyter Notebook" or re.search(r"\b(ai|ml|llm|rag|agents?|models?|neural|gpt|claude|gemini|mlops|nlp)\b", re.sub(r"[-_]", " ", words)):
        layers = [[(110 + i * 66, 80 + (j - (n - 1) / 2) * 32) for j in range(n)] for i, n in enumerate((3, 4, 4, 2))]
        art = "".join(f'<path d="M{a[0]} {a[1]}L{b[0]} {b[1]}" stroke="#2f4378"/><path class="s" style="animation-delay:-{rnd.random() * 4:.1f}s" d="M{a[0]} {a[1]}L{b[0]} {b[1]}" stroke="{color}" stroke-width="2"/>'
                      for p, q in zip(layers, layers[1:]) for a in p for b in q)
        art += "".join(f'<circle class="n" style="animation-delay:{i * .4 + j * .1:.1f}s" cx="{x}" cy="{y}" r="9" fill="{color}"/>' for i, l in enumerate(layers) for j, (x, y) in enumerate(l))
        return art, ".s{stroke-dasharray:8 90;animation:s 4s linear infinite}@keyframes s{from{stroke-dashoffset:98}}.n{animation:n 2.4s infinite}@keyframes n{0%,100%{opacity:.45}40%{opacity:1}}"
    if main in ("Java", "Kotlin", "Swift", "Dart"):
        art = f'<rect x="168" y="14" width="84" height="180" rx="14" fill="{BG}" stroke="{color}" stroke-width="3"/><rect x="196" y="21" width="28" height="5" rx="2.5" fill="{LINE}"/>'
        art += "".join(f'<g class="m" style="animation-delay:{i * .5:.1f}s"><rect x="178" y="{36 + i * 32}" width="64" height="24" rx="6" fill="#1b2947"/><circle cx="191" cy="{48 + i * 32}" r="6" fill="{color}"/><rect x="203" y="{45 + i * 32}" width="{rnd.randint(18, 32)}" height="5" rx="2.5" fill="{DIM}"/></g>' for i in range(4))
        art += "".join(f'<circle class="r" style="animation-delay:-{i}s" cx="210" cy="86" r="62" fill="none" stroke="{color}" stroke-width="2"/>' for i in range(3))
        return art, ".m{animation:m 6s ease-out infinite both}@keyframes m{0%{opacity:0;transform:translateY(14px)}10%,92%{opacity:1;transform:none}100%{opacity:0}}.r{transform-origin:210px 86px;animation:r 3s ease-out infinite}@keyframes r{from{transform:scale(.8);opacity:.6}to{transform:scale(2.4);opacity:0}}"
    web = main in ("HTML", "CSS", "JavaScript", "TypeScript", "Vue", "Svelte", "Astro")
    art = f'<rect x="50" y="18" width="320" height="170" rx="10" fill="{BG}" stroke="#3a4f86" stroke-width="2"/><path d="M50 42H370" stroke="#3a4f86" stroke-width="2"/>'
    art += "".join(f'<circle cx="{66 + i * 15}" cy="30" r="4" fill="{c}"/>' for i, c in enumerate((RED, GOLD, GREEN)))
    if web:
        blocks = [(64, 54, 292, 34, color), (64, 98, 90, 48, "#27407a"), (165, 98, 90, 48, "#27407a"), (266, 98, 90, 48, "#27407a")]
        art += "".join(f'<rect class="m" style="animation-delay:{i * .5:.1f}s" x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{c}"/>' for i, (x, y, w, h, c) in enumerate(blocks))
        art += '<path class="p" d="M0 0L0 20L5 15L9 24L13 22L9 14L16 14Z" fill="#fff" stroke="#0b1428"/>'
        return art, ".m{animation:m 6s ease-out infinite both}@keyframes m{0%{opacity:0;transform:translateY(12px)}10%,92%{opacity:1;transform:none}100%{opacity:0}}.p{animation:p 6s ease-in-out infinite}@keyframes p{0%,100%{transform:translate(330px,130px)}35%{transform:translate(200px,66px)}70%{transform:translate(110px,112px)}}"
    css = ""
    for i in range(6):
        x = 66 + rnd.choice((0, 0, 16, 32))
        art += f'<g class="k{i}" style="transform-origin:{x}px 0">'
        for w in (rnd.randint(24, 60), rnd.randint(40, 90), rnd.randint(20, 60)):
            art += f'<rect x="{x}" y="{56 + i * 17}" width="{w}" height="7" rx="3.5" fill="{rnd.choice((color, TXT, PURPLE, DIM))}"/>'
            x += w + 8
        art += "</g>"
        css += f".k{i}{{animation:k{i} 8s -3s steps(14) infinite}}@keyframes k{i}{{0%,{i * 12}%{{transform:scaleX(0)}}{i * 12 + 12}%,95%{{transform:scaleX(1)}}100%{{transform:scaleX(0)}}}}"
    return art, css


def draw_repo(repo):
    color = [CYAN, GOLD, GREEN, PURPLE, RED][sum(map(ord, repo["name"])) % 5]
    art, css = repo_art(repo, color)
    safe = lambda s: html.escape(s, quote=True)
    title = textwrap.shorten(re.sub(r"[-_]+", " ", repo["name"]).strip().capitalize(), 30, placeholder="…") or repo["name"][:30]
    about = " ".join((repo["description"] or f"A new {repo['stack'][0]} project.").split())
    lines = textwrap.wrap(about, 50, max_lines=2, placeholder="…")
    stack = textwrap.shorten(" · ".join(repo["stack"]), 52, placeholder="…")
    body = (f'<defs><clipPath id="c"><rect x="2" y="2" width="416" height="158" rx="14"/></clipPath></defs><rect x="1.5" y="1.5" width="417" height="271" rx="15" fill="{BG}" stroke="{color}" stroke-width="2"/>'
            f'<g clip-path="url(#c)"><rect width="420" height="160" fill="#101c3a"/>{art}</g><path d="M2 160H418" stroke="{LINE}"/>' + text(18, 190, safe(title), 19, TXT, 700)
            + f'<g class="new"><rect x="360" y="173" width="42" height="20" rx="10" fill="{color}"/>' + text(381, 187, "NEW", 11, BG, 800, "middle") + "</g>"
            + "".join(text(18, 214 + i * 19, safe(l), 14, DIM) for i, l in enumerate(lines)) + text(18, 257, safe(stack), 11.5, color, font=MONO))
    return svg(420, 274, safe(f"{title}: {about}"), css + ".new{animation:new 1.6s ease-in-out infinite alternate}@keyframes new{to{opacity:.55}}", body)


def update_repos():
    """Redraws the cards for new repos and lists them in the README. The section only exists when there is one."""
    readme = README.read_text()
    repos = new_repos(readme)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("new-*.svg"):
        old.unlink()
    cards = ""
    for r in repos:
        (OUT / f"new-{r['name']}.svg").write_text(draw_repo(r))
        alt = html.escape(" ".join(f"{r['name']}: {r['description'] or 'a new project'}".split()), quote=True)
        cards += f'<a href="https://github.com/{OWNER}/{r["name"]}"><img src="assets/play/new-{r["name"]}.svg" width="375" alt="{alt}"></a>\n'
    section = f'\n## Fresh from the workshop\n\n<p align="center">\n{cards}</p>\n\n' if cards else "\n"
    README.write_text(readme.split(START)[0] + START + section + END + readme.split(END)[1])


# ---- Commands ----
def redraw(state, total, weeks, today):
    days = [d for w in weeks for d in w]
    idle = next((i for i, d in enumerate(reversed(days)) if d), 99)
    state["pet"]["xp"] = max(state["pet"]["xp"], total + 2 * state["pet"]["meals"])
    OUT.mkdir(parents=True, exist_ok=True)
    for name, phone in (("streak", False), ("streak-phone", True)):
        (OUT / f"{name}.svg").write_text(streak_card(days, total, state["pet"], idle, weeks, today, phone))
    (OUT / "boss-card.svg").write_text(draw_boss(state))


def update():
    state = json.loads(STATE.read_text()) if STATE.exists() else new_state()
    now, replies = int(time.time()), []
    for number, title, user, made in new_moves(state["done"]):
        if number in state["done"]:  # played before, but the reply failed
            replies.append([number, "Your move already counted. Thanks for playing!"])
            continue
        replies.append([number, play(state, title, user, made)])
        state["done"].append(number)
    state["done"] = state["done"][-200:]
    state["seen"] = {k: t for k, t in state["seen"].items() if now - t < COOLDOWN}
    redraw(state, *commit_weeks())
    update_repos()
    STATE.write_text(json.dumps(state, indent=1) + "\n")
    REPLIES.write_text(json.dumps(replies))
    print(f"{len(replies)} moves played")


def reply():
    for number, message in json.loads(REPLIES.read_text()):
        footer = f"\n\n[Back to the playground](https://vignex-tech.github.io/Vignex-tech/play/). The picture on the profile can take a few minutes to change."
        api("POST", f"/repos/{REPO}/issues/{number}/comments", {"body": message + footer})
        api("PATCH", f"/repos/{REPO}/issues/{number}", {"state": "closed", "state_reason": "completed"})


if __name__ == "__main__":
    {"update": update, "reply": reply}[sys.argv[1]]()
