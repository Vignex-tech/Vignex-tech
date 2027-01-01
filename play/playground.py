"""Runs the playground on my profile: the community boss, the robot, the commit city and the cards for new repos.

Visitors play on docs/play, and can save a move for everyone by opening an issue with a fixed title.
Each run reads the recent "play:" issues, also ones the player already closed, updates state.json, redraws the pictures and writes the replies. Only the exact titles in MOVES
do anything, and nothing a visitor types is ever executed or shown.

New public repos get a card by themselves. Forks, archived and empty repos are skipped, and so is any repo with
the topic "hide-from-profile" or one the README already links to. The card text is the repo's description.

  python play/playground.py update   apply moves and redraw
  python play/playground.py reply    answer and close the issues handled by "update"
"""
import base64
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


def count_visits(known):
    """Profile views so far, from the counter behind the invisible picture at the end of the README. Reading it adds one.
    If the service is down or answers oddly, the last known number stays."""
    try:
        with urllib.request.urlopen(f"https://komarev.com/ghpvc/?username={OWNER}", timeout=15) as r:
            numbers = re.findall(r">([\d,]+)</text>", r.read(20000).decode("utf-8", "replace"))
        return max(known, int(numbers[-1].replace(",", "")))
    except (OSError, ValueError, IndexError) as e:
        print("visit counter skipped:", type(e).__name__)
        return known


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
            "pet": {"xp": 0, "meals": 0, "pats": 0, "last": ""}, "seen": {}, "done": [], "visits": 0}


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


def art(name, x, y, w, h, extra=""):
    """One painted layer from docs/play/art (the play page uses the same files), stored inside the SVG so GitHub can show it."""
    data = base64.b64encode((ROOT / "docs/play/art" / f"{name}.webp").read_bytes()).decode()
    return f'<image {extra} x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="none" href="data:image/webp;base64,{data}"/>'


def patch_scene(level, mood):
    """Patch in his own pixels (396 x 565), sitting. Eyes and mouth are drawn on top, so he can blink, chew and look at the cat."""
    eye = "#6ff7e6"
    if mood == "sleepy":
        face = (f'<path d="M156 176q25 20 50 0M271 173q21 20 42 0" fill="none" stroke="{eye}" stroke-width="9" stroke-linecap="round"/><ellipse class="nap" cx="240" cy="224" rx="8" ry="9" fill="{eye}"/>'
                + "".join(f'<text class="z" style="animation-delay:-{k * 1.3:.1f}s" x="345" y="60" font-size="44" font-weight="800" fill="#cdd8fa" {SANS}>z</text>' for k in range(3)))
    else:
        eyes = (f'<g class="look"><g class="blink"><ellipse cx="181" cy="174" rx="27" ry="29" fill="{eye}"/><ellipse cx="292" cy="171" rx="22" ry="28" fill="{eye}"/><circle cx="191" cy="163" r="8" fill="#fff"/><circle cx="300" cy="160" r="7" fill="#fff"/></g>'
                '<path class="cross" d="M140 128L216 128L214 166L140 146ZM262 128L330 128L330 142L262 163Z" fill="#0f1118"/></g>')
        mouth = (f'<path class="smile" d="M224 220q9 11 17 0q8 11 17 0" fill="none" stroke="{eye}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/><ellipse class="open" cx="241" cy="225" rx="17" ry="15" fill="{eye}"/>'
                 if mood == "happy" else f'<path d="M225 230q16 -16 32 0" fill="none" stroke="{eye}" stroke-width="6" stroke-linecap="round"/><path class="tear" d="M318 200q12 17 0 24q-12 -7 0 -24Z" fill="#93c5fd"/>')
        face = f'<g filter="url(#glow)">{eyes}{mouth}</g><ellipse cx="146" cy="216" rx="15" ry="8" fill="#fb7185" opacity=".55"/><ellipse cx="312" cy="212" rx="12" ry="7" fill="#fb7185" opacity=".55"/>'
    crown = f'<path d="M132 34L140 -34L172 2L196 -46L220 2L252 -34L260 34Q196 8 132 34Z" fill="{GOLD}" stroke="#0c1024" stroke-width="4" stroke-linejoin="round"/>' if level >= 10 else ""
    limb = ('<path d="M304 340L320 410" stroke="#14202a" stroke-width="35" stroke-linecap="round"/>'
            '<path d="M304 340L320 410" stroke="#cbcad4" stroke-width="30" stroke-linecap="round"/>')
    hand = ('<g transform="translate(320 416) rotate(-10)"><path d="M-13 4V30H13V4Z" fill="#cbcad4" stroke="#14202a" stroke-width="2.7" stroke-linejoin="round"/><g class="palm"><g class="hand" fill="#dfe0ea" stroke="#14202a" stroke-width="2.6" stroke-linejoin="round">'
            '<g transform="translate(-15 27) rotate(27)"><path d="M0 -3V20" stroke="#14202a" stroke-width="7"/><rect x="-8" y="0" width="16" height="13" rx="2.5"/><rect x="-7.5" y="15.5" width="15" height="14" rx="5"/></g>'
            '<g transform="translate(0 32) rotate(0)"><path d="M0 -3V20" stroke="#14202a" stroke-width="7"/><rect x="-8" y="0" width="16" height="13" rx="2.5"/><rect x="-7.5" y="15.5" width="15" height="14" rx="5"/></g>'
            '<g transform="translate(15 27) rotate(-27)"><path d="M0 -3V20" stroke="#14202a" stroke-width="7"/><rect x="-8" y="0" width="16" height="13" rx="2.5"/><rect x="-7.5" y="15.5" width="15" height="14" rx="5"/></g>'
            '<g transform="translate(17 11) rotate(-82)"><path d="M0 -3V18" stroke="#14202a" stroke-width="7"/><rect x="-8" y="0" width="16" height="11" rx="2.5"/><rect x="-7.5" y="13.5" width="15" height="13" rx="5"/></g>'
            '<path d="M-14 4H14L19 11V26L14 32H-14L-19 26V11Z"/><path d="M-14 5L-18 11V26L-14 31H-9V5Z" fill="#8c98b2" stroke="none"/><circle cx="2" cy="18" r="5.5" fill="#6ff7e6" stroke-width="2"/></g></g><rect x="-20" y="-6" width="40" height="13" rx="6" fill="#14202a"/></g>')
    return (f'<ellipse cx="190" cy="535" rx="185" ry="20" fill="#070818" opacity=".5"/><g class="sit"><ellipse cx="196" cy="300" rx="62" ry="26" fill="#0e1a22"/><g class="shoo">{limb}{art("robot-arm", 280, 300, 80, 160)}{hand}</g>{art("body", 0, 240, 396, 325)}<circle class="core" cx="233" cy="349" r="17" fill="{eye}" filter="url(#glow)"/>'
            f'<g class="head"><g class="jolt">{art("head", 0, 0, 396, 310)}{face}{crown}</g></g></g>')


def cat_scene():
    """The cat, in its own pixels with its front paw at 0,0. Three poses take turns: walking, sitting and poking."""
    walk = "".join(art(n, -60, -567, 620, 585, f'class="{c}"') for n, c in (("cat-tail", "tail"), ("cat-ff", "ff"), ("cat-fb", "fb"), ("cat-walk", "trunk"), ("cat-nb", "nb"), ("cat-nf", "nf")))
    return (f'<ellipse class="shade" cx="190" cy="4" rx="250" ry="15" fill="#070818" opacity=".5"/><g class="walk"><g class="turn"><g class="step">{walk}</g></g></g>'
            f'<g class="still">{art("cat-sit", -75, -567, 405, 585)}</g><g class="poke">{art("cat-poke", -202, -567, 620, 585)}{art("cat-arm", -202, -567, 620, 585, 'class="paw"')}</g>'
            f'<g class="meow"><path d="M20 -690h180a24 24 0 0 1 24 24v44a24 24 0 0 1 -24 24h-118l-34 34v-34h-28a24 24 0 0 1 -24 -24v-44a24 24 0 0 1 24 -24Z" fill="#f4f0ff"/><text x="110" y="-627" font-size="58" font-weight="800" fill="#2a1f55" text-anchor="middle" {SANS}>meow</text></g>')


def streak_card(days, total, pet, idle_days, weeks, today, phone=False):
    """The streak, the last seven days, and a town where each week with commits is a building. Patch eats commits in front of it while the cat drops by."""
    current, longest = streaks(days)
    level = int(math.sqrt(pet["xp"] / 10)) + 1
    low, high = 10 * (level - 1) ** 2, 10 * level ** 2
    mood, line = (("happy", "Full of fresh commits!") if idle_days <= 2 else ("sleepy", "Waiting for a commit...")
                  if idle_days <= 6 else ("hungry", "So hungry. Please feed me."))
    w, h, ground, x0, count, pitch, wide = (420, 493, 388, 176, 10, 24, 20) if phone else (846, 363, 258, 300, 16, 33.4, 28)
    weeks, rnd = weeks[-count:], random.Random(4)
    size, px, floor = .39, 10 if phone else 30, ground + 34
    body = (f'<defs><linearGradient id="s" x2="0" y2="1"><stop stop-color="#14163a"/><stop offset="{(ground - 260) / h if phone else 1:.2f}" stop-color="#1b1e44"/></linearGradient><linearGradient id="m" x2="0" y2="1"><stop stop-color="#1b1e44"/><stop offset="1" stop-color="#1b1e44" stop-opacity="0"/></linearGradient><filter id="glow" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="9" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
            f'<clipPath id="c"><rect width="{w}" height="{h}" rx="18"/></clipPath></defs><g clip-path="url(#c)"><rect width="{w}" height="{h}" fill="url(#s)"/>' + art("sky", -300 if phone else 0, ground - 258, 846, 363))
    if phone:
        body += f'<rect y="{ground - 260}" width="{w}" height="90" fill="url(#m)"/>'
    for _ in range(40):
        body += f'<circle class="t" style="animation-delay:-{rnd.random() * 4:.1f}s" cx="{rnd.randint(0, w)}" cy="{rnd.randint(0, ground - 130)}" r="{rnd.choice((.7, 1, 1.3))}" fill="#e6e0ff"/>'
    # the town
    for i, week in enumerate(weeks):
        x, lit = x0 + i * pitch, sum(1 for d in week if d)
        mid = x + wide / 2
        body += f'<g class="b" style="transform-origin:0 {ground}px;animation-delay:{i * .05:.2f}s">'
        if not lit:  # a quiet week is a park
            kind = rnd.randint(0, 2)
            if kind == 0:
                body += f'<rect x="{mid - 1.5:.0f}" y="{ground - 16}" width="3" height="16" fill="#1d1736"/><circle cx="{mid:.0f}" cy="{ground - 23}" r="{wide * .42:.0f}" fill="#2c3a5e"/><circle cx="{mid - 4:.0f}" cy="{ground - 27}" r="4.5" fill="#465a86"/>'
            elif kind == 1:
                body += f'<path d="M{mid - wide * .4:.0f} {ground}L{mid:.0f} {ground - 38}L{mid + wide * .4:.0f} {ground}Z" fill="#26325a"/><path d="M{mid - wide * .4:.0f} {ground}L{mid:.0f} {ground - 38}V{ground}Z" fill="#35446f"/>'
            else:
                body += f'<path d="M{mid - 8:.0f} {ground}V{ground - 27}H{mid:.0f}" fill="none" stroke="#1d1736" stroke-width="2.5"/><circle cx="{mid + 1:.0f}" cy="{ground - 24}" r="10" fill="#ffc98a" opacity=".22"/><circle cx="{mid + 1:.0f}" cy="{ground - 24}" r="3.5" fill="#ffe2b0"/><circle cx="{mid + 7:.0f}" cy="{ground - 4}" r="6" fill="#2c3a5e"/>'
        else:
            floors, now = (lit + 1) // 2, i == len(weeks) - 1
            tall = max(22 + floors * 17, min(132, 30 + 20 * math.log2(1 + sum(week))))
            top, gap = ground - tall, (tall - 18) / floors
            body += (f'<rect x="{x:.1f}" y="{top:.0f}" width="{wide}" height="{tall:.0f}" fill="{"#3b3478" if now else "#2a2350"}"/><rect x="{x + wide * .72:.1f}" y="{top:.0f}" width="{wide * .28:.1f}" height="{tall:.0f}" fill="#120e2c" opacity=".4"/>'
                     f'<rect x="{x - 1:.1f}" y="{top - 3:.0f}" width="{wide + 2}" height="4" fill="{"#8fe9ff" if now else "#54458c"}"/>')
            for k in range(lit):  # one lit window for each day with commits
                wx, wy = x + wide * (.16 if k % 2 == 0 else .58), top + 9 + (k // 2) * gap
                body += f'<g class="w" style="animation-delay:-{rnd.random() * 9:.1f}s"><rect x="{wx - 2.5:.1f}" y="{wy - 2.5:.0f}" width="{wide * .26 + 5:.1f}" height="{min(11, gap - 5) + 5:.0f}" rx="3" fill="#ffb45e" opacity=".28"/><rect x="{wx:.1f}" y="{wy:.0f}" width="{wide * .26:.1f}" height="{min(11, gap - 5):.0f}" fill="#ffdf9e"/></g>'
            if tall > 115:
                body += f'<path d="M{mid:.0f} {top - 3:.0f}v-13" stroke="#54458c" stroke-width="2"/><circle class="t" cx="{mid:.0f}" cy="{top - 17:.0f}" r="2.5" fill="{RED}"/>'
        body += "</g>"
    month, names = "", []
    for i, week in enumerate(weeks):  # name each month under the first week that reaches it
        later = sum(len(k) for k in weeks[i + 1:])
        name = (today - datetime.timedelta(days=later)).strftime("%b")
        if name != month:
            names.append((x0 + i * pitch + wide / 2, name))
        month = name
    if len(names) > 1 and names[1][0] - names[0][0] < 34:  # no room for a month that only just shows
        names.pop(0)
    labels = "".join(text(f"{x:.0f}", ground + 56, name, 13, TXT if name == today.strftime("%b") else DIM, 700, "middle") for x, name in names)
    as_of = f"As of {today.day} {today:%b %Y}"
    note = "Each building is a week, each lit window a day with commits."
    body += labels + (text(14, h - 27, note, 12.5, DIM) + text(14, h - 9, as_of, 12.5, DIM) if phone else text(20, h - 11, as_of, 12, DIM) + text(w - 14, h - 11, note + " Quiet weeks are parks.", 12, DIM, anchor="end"))
    # Patch, the commits he eats, and the cat
    body += f'<g transform="translate({px} {floor - 220}) scale({size})">{patch_scene(level, mood)}</g>'
    mx, my = px + 241 * size, floor - 220 + 225 * size
    sx, sy = x0 + (len(weeks) - 1) * pitch + wide / 2, ground - 70
    if mood == "happy":
        for k in range(2):
            body += (f'<g class="fx" style="animation-delay:-{k * 3}s"><g class="fy" style="animation-delay:-{k * 3}s"><g class="fs" style="animation-delay:-{k * 3}s"><rect x="-11" y="-11" width="22" height="22" rx="6" fill="#39d353" opacity=".25"/><rect x="-7" y="-7" width="14" height="14" rx="3.5" fill="#39d353" stroke="#b6ffc4" stroke-width="1.5"/></g></g></g>')
        body += "".join(f'<rect class="crumb" style="--x:{dx}px" x="{mx - 2:.0f}" y="{my + 2:.0f}" width="4" height="4" rx="1" fill="#39d353"/>' for dx in (-16, -6, 7, 17))
    stop, big_cat = px + 186, .215 if phone else .245
    body += f'<g transform="translate(0 {floor - 7})"><g class="cat"><g transform="scale({big_cat})">{cat_scene()}</g></g></g>'
    bar = 150 if phone else 200
    bx, by = (16, 172) if phone else (20, 28)
    part = max(.05, (pet["xp"] - low) / (high - low))
    body += (text(bx, by, "Patch", 19, TXT, 800) + text(bx + bar, by, f"Level {level}", 14, CYAN, 700, "end")
             + f'<rect x="{bx}" y="{by + 8}" width="{bar}" height="8" rx="4" fill="#0c0f2c"/><rect class="x" style="transform-origin:{bx}px 0" x="{bx}" y="{by + 8}" width="{bar * part:.0f}" height="8" rx="4" fill="{CYAN}"/>'
             + (text(w - 16, by, line, 13, DIM, anchor="end") if phone else text(bx, floor + 22, line, 13, TXT)))
    # streak
    fx, fy = (16, 14) if phone else (300, 14)
    fire = ('<path d="M44 22C50 36 64 42 62 58C61 70 53 76 44 76C35 76 26 70 26 58C26 50 32 46 34 38C38 42 40 44 40 48C45 42 46 32 44 22Z" fill="#fb923c"/>'
            f'<path d="M45 48C48 55 54 58 53 65C52 71 49 74 44 74C39 74 35 71 35 65C35 60 39 58 40 54C43 56 45 54 45 48Z" fill="{GOLD}"/>')
    big = 58 if current < 100 else 38
    after = fx + 64 + big * .57 * len(str(current))
    lively = 'class="fire"' if current else 'opacity=".25"'
    body += (f'<g transform="translate({fx - 32} {fy - 24}) scale(1.28)"><g {lively}>{fire}</g></g>' + text(fx + 58, fy + 53, f"{current}", big, "#fff", 800)
             + text(after, fy + 32, "day" if current == 1 else "days", 20, "#fb923c", 800) + text(after, fy + 52, "in a row", 16, TXT, 600))
    facts = ((longest, "best streak", GOLD), (total, "contributions this year" if phone or current < 100 else "contributions", CYAN))
    for i, (n, label, color) in enumerate(facts):
        y = (fy + 24 if phone else fy + 22) + i * 30
        x = max(206, after + 74) if phone else max(482, after + 78)
        body += f'<text x="{x}" y="{y}" font-size="{21}" fill="{color}" font-weight="800" {SANS}>{n:,}<tspan dx="7" font-size="13" font-weight="400" fill="{DIM}">{label}</tspan></text>'
    # the last seven days
    gap, r = (58, 12) if phone else (21.5, 9)
    dx, dy = (36, 106) if phone else (692, fy + 24)
    last = days[-7:]
    for i, d in enumerate(last):
        x, day = dx + i * gap, "SMTWTFS"[(len(weeks[-1]) - len(last) + i) % 7]
        today = i == len(last) - 1
        body += (f'<circle cx="{x}" cy="{dy}" r="{r}" fill="{"#fb923c" if d else "#1b2450"}" stroke="{"#fff" if today else ("#fdba74" if d else "#3a4a86")}" stroke-width="{2 if today else 1.2}"/>'
                 + (f'<path d="M{x - 4} {dy}l3 3.4l5.4 -6.4" fill="none" stroke="{BG}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>' if d else "")
                 + text(x, dy + r + 15, day, 12, TXT if today else DIM, 700 if today else 400, "middle"))
    far = w + 40
    css = (".t{animation:t 4s infinite}@keyframes t{50%{opacity:.15}}.b{animation:b .7s ease-out both}@keyframes b{from{transform:scaleY(0)}}.w{animation:w 9s infinite}@keyframes w{0%,92%,100%{opacity:1}95%{opacity:.3}}"
           ".fire{transform-origin:44px 76px;animation:fi .9s ease-in-out infinite alternate}@keyframes fi{from{transform:scale(1,.93)}to{transform:scale(.95,1.06) rotate(2deg)}}"
           ".x{animation:x 1.2s ease-out}@keyframes x{from{transform:scaleX(0)}}"
           # Patch: breathing, blinking, chewing once every 3 seconds
           ".sit{transform-origin:190px 545px;animation:sit 2.4s ease-in-out infinite alternate}@keyframes sit{to{transform:scale(1.008,.985)}}"
           ".blink{transform-origin:0 173px;animation:blink 4.7s infinite}@keyframes blink{0%,94%,100%{transform:none}97%{transform:scaleY(.08)}}"
           ".open{opacity:0;transform-origin:241px 225px;animation:open 3s infinite}@keyframes open{0%,32%{opacity:0;transform:scale(.3)}40%,49%{opacity:1;transform:none}53%{opacity:1;transform:scale(1,.15)}59%{opacity:1;transform:scale(.9,.6)}65%{opacity:1;transform:scale(1,.15)}71%{opacity:1;transform:scale(.9,.55)}77%{opacity:1;transform:scale(1,.15)}78%,100%{opacity:0;transform:scale(1,.15)}}"
           ".smile{animation:smile 3s infinite}@keyframes smile{0%,32%{opacity:1}34%,77%{opacity:0}79%,100%{opacity:1}}"
           ".head{transform-origin:196px 300px;animation:head 3s ease-in-out infinite}@keyframes head{0%,30%,100%{transform:none}44%{transform:translateY(-5px) rotate(2deg)}53%,65%,77%{transform:translateY(5px)}59%,71%{transform:none}}"
           ".core{animation:core 3s infinite}@keyframes core{0%,50%,100%{opacity:.35}60%{opacity:1}}.nap{transform-origin:240px 224px;animation:nap 2.4s ease-in-out infinite alternate}@keyframes nap{to{transform:scale(1.4)}}"
           ".z{opacity:0;animation:z 3.9s linear infinite}@keyframes z{20%{opacity:.9}100%{opacity:0;transform:translate(70px,-120px)}}.tear{animation:tear 3s ease-in infinite}@keyframes tear{0%{opacity:0}20%{opacity:1}100%{opacity:0;transform:translateY(60px)}}"
           # commits: they leave this week's building and arrive at his mouth, one every 3 seconds
           f".fx{{transform:translateX({(sx + mx) / 2:.0f}px);animation:fx 6s linear infinite}}@keyframes fx{{0%{{transform:translateX({sx:.0f}px)}}75%,100%{{transform:translateX({mx:.0f}px)}}}}"
           f".fy{{transform:translateY({ground - 150}px);animation:fy 6s infinite}}@keyframes fy{{0%{{transform:translateY({sy}px);animation-timing-function:ease-out}}26%{{transform:translateY({ground - 150}px);animation-timing-function:ease-in-out}}{46 if phone else 62}%,100%{{transform:translateY({my:.0f}px)}}}}"
           ".fs{animation:fs 6s linear infinite}@keyframes fs{0%{opacity:0;transform:scale(.3)}8%{opacity:1;transform:none}66%{opacity:1;transform:rotate(360deg)}75%{opacity:1;transform:rotate(400deg) scale(.55)}76%,100%{opacity:0;transform:rotate(400deg) scale(.2)}}"
           ".crumb{opacity:0;animation:crumb 3s infinite}@keyframes crumb{0%,51%{opacity:0;transform:none}53%{opacity:1}72%,100%{opacity:0;transform:translate(var(--x),34px) rotate(160deg)}}"
           # the cat: one visit every 24 seconds
           f".cat{{transform:translateX({stop}px);animation:cat 24s linear infinite}}@keyframes cat{{0%,24%{{transform:translateX({far}px)}}42%,58.5%{{transform:translateX({stop}px)}}60%,70%{{transform:translateX({stop + 16}px)}}90%,100%{{transform:translateX({far}px)}}}}"
           ".walk,.poke,.meow{opacity:0}.walk{animation:walk 24s step-end infinite}@keyframes walk{0%{opacity:1}42%{opacity:0}70%{opacity:1}}.still{animation:still 24s step-end infinite}@keyframes still{0%{opacity:0}42%{opacity:1}49%{opacity:0}58.5%{opacity:1}70%{opacity:0}}"
           ".poke{animation:poke 24s step-end infinite}@keyframes poke{0%{opacity:0}49%{opacity:1}58.5%{opacity:0}}.turn{transform-origin:240px 0;animation:turn 24s step-end infinite}@keyframes turn{0%{transform:none}70%{transform:scaleX(-1)}}"
           ".meow{transform-origin:60px -560px;animation:meow 24s infinite}@keyframes meow{0%,43%{opacity:0;transform:scale(.4)}44%,48%{opacity:1;transform:none}49%,100%{opacity:0;transform:scale(.9)}}"
           ".paw{transform-origin:-22px -262px;animation:paw .56s ease-in-out infinite alternate}@keyframes paw{from{transform:rotate(8deg)}to{transform:rotate(-16deg)}}"
           ".step{animation:step .36s ease-in-out infinite alternate}@keyframes step{to{transform:translateY(-9px)}}"
           ".nf{transform-origin:100px -180px;animation:nf .72s ease-in-out infinite alternate}@keyframes nf{from{transform:none}to{transform:rotate(-40deg)}}.ff{transform-origin:128px -160px;animation:ff .72s ease-in-out infinite alternate}@keyframes ff{from{transform:rotate(-18deg)}to{transform:rotate(22deg)}}"
           ".fb{transform-origin:250px -132px;animation:fb .72s ease-in-out infinite alternate}@keyframes fb{from{transform:rotate(14deg)}to{transform:rotate(-22deg)}}.nb{transform-origin:362px -122px;animation:nb .72s ease-in-out infinite alternate}@keyframes nb{from{transform:rotate(-8deg)}to{transform:rotate(20deg)}}"
           ".tail{transform-origin:395px -225px;animation:tail 1.1s ease-in-out infinite alternate}@keyframes tail{from{transform:rotate(-16deg)}to{transform:rotate(4deg)}}"
           # he notices the cat, and is not impressed
           ".look{animation:look 24s infinite}@keyframes look{0%,36%{transform:none}39%,80%{transform:translate(13px,6px)}84%,100%{transform:none}}.cross{opacity:0;animation:cross 24s step-end infinite}@keyframes cross{0%{opacity:0}50%{opacity:1}73%{opacity:0}}"
           ".jolt{transform-origin:196px 300px;animation:jolt 24s infinite}@keyframes jolt{0%,50%,58%,100%{transform:none}51.5%,56%{transform:rotate(-4deg)}53.5%{transform:rotate(1deg)}60%,71%{transform:rotate(3deg)}}"
           # ... so he waves it away
           ".shoo{transform-origin:304px 338px;animation:shoo 24s ease-in-out infinite}@keyframes shoo{0%,57%,75%,100%{transform:none}"
           + "".join(f"{59 + k * 1.2:.1f}%{{transform:rotate({-122 if k % 2 == 0 else -84}deg)}}" for k in range(11)) + "}"
           ".palm{opacity:0;animation:palm 24s step-end infinite}@keyframes palm{0%{opacity:0}57.4%{opacity:1}74.4%{opacity:0}}.hand{transform-origin:0 2px;animation:hand .29s ease-in-out infinite alternate}@keyframes hand{from{transform:rotate(-13deg)}to{transform:rotate(13deg)}}")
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


def visit_sign(visits):
    """A lit rooftop sign with the number of visits and the cat asleep on top. Below 100 it says the visitor is early."""
    early = visits < 100
    rnd = random.Random(9)
    stars = "".join(f'<circle class="t" style="animation-delay:-{rnd.random() * 4:.1f}s" cx="{rnd.randint(8, 412)}" cy="{rnd.randint(6, 80)}" r="{rnd.choice((.7, 1, 1.3))}" fill="#e6e0ff"/>' for _ in range(22))
    words = (text(210, 119, "You're early", 29, GOLD, 800, "middle") + text(210, 142, "The counter lights up at 100 visits", 12.5, TXT, 400, "middle") if early else
             text(210, 121, f"{visits:,}", 34, GOLD, 800, "middle") + text(210, 143, "visits so far", 14, TXT, 400, "middle"))
    zs = "".join(f'<text class="z" style="animation-delay:-{k * 1.3:.1f}s" x="208" y="48" font-size="17" font-weight="800" fill="#cdd8fa" {SANS}>z</text>' for k in range(3))
    body = ('<defs><clipPath id="c"><rect width="420" height="200" rx="16"/></clipPath><filter id="g" x="-20%" y="-40%" width="140%" height="180%"><feGaussianBlur stdDeviation="5" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>'
            f'<g clip-path="url(#c)">{art("sky", -230, -84, 846, 363)}{stars}<ellipse cx="210" cy="190" rx="150" ry="9" fill="{CYAN}" opacity=".16"/><path d="M110 150V188M310 150V188" stroke="#0e1330" stroke-width="8"/>'
            f'<rect x="76" y="84" width="268" height="70" rx="11" fill="#0d1230"/><g class="n" filter="url(#g)"><rect x="76" y="84" width="268" height="70" rx="11" fill="none" stroke="{CYAN}" stroke-width="3"/>{words}</g>'
            f'<g class="s">{art("cat-nap", 212, 29, 130, 57.5)}</g>{zs}</g>')
    css = (".t{animation:t 4s infinite}@keyframes t{50%{opacity:.15}}.n{animation:n 7s infinite}@keyframes n{0%,90%,94%,100%{opacity:1}92%{opacity:.55}96%{opacity:.7}}"
           ".s{transform-origin:277px 86px;animation:s 2.6s ease-in-out infinite alternate}@keyframes s{to{transform:scale(1.01,1.045)}}"
           ".z{opacity:0;animation:z 3.9s linear infinite}@keyframes z{20%{opacity:.9}100%{opacity:0;transform:translate(-26px,-44px)}}")
    return svg(420, 200, "You're early: the visit counter lights up at 100 visits" if early else f"{visits:,} visits so far", css, body)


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
    for name, phone in (("patch-town", False), ("patch-town-phone", True)):
        (OUT / f"{name}.svg").write_text(streak_card(days, total, state["pet"], idle, weeks, today, phone))
    (OUT / "boss-card.svg").write_text(draw_boss(state))
    (OUT / "visits.svg").write_text(visit_sign(state.get("visits", 0)))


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
    state["visits"] = count_visits(state.get("visits", 0))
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
