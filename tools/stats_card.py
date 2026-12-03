"""Draws the "receipts" card (contribution total and streaks) for the profile README from the public contribution calendar.

Runs in GitHub Actions (see .github/workflows/notebook-stats.yml). Standard library only.
Reads the same calendar your profile shows, so the numbers always match it.

    python3 tools/stats_card.py                # fetch and write both SVGs
    python3 tools/stats_card.py --html page.html   # use a saved calendar page instead
"""
import datetime as dt
import html as H
import json, math, os, random, re, sys, urllib.request

USER = os.environ.get("GH_USER", "MoheebAbusamra")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
OUT = os.path.join(ROOT, "assets")
FONTS = json.load(open(os.path.join(HERE, "fonts.json")))

PAL = {
    "light": dict(paper="#FAF7F2", dots="#DCCFC3", ink="#1A1617", muted="#6E6264", accent="#800020", note="#B85D67",
                  stroke="#800020", levels=["#ECE3D9", "#E5B9C0", "#C9798A", "#A23A50", "#800020"]),
    "dark":  dict(paper="#1A1617", dots="#3B3134", ink="#FAF7F2", muted="#A89B9D", accent="#D27A85", note="#C46A75",
                  stroke="#B85D67", levels=["#2A2326", "#4E2832", "#7C3344", "#A8495E", "#D27A85"]),
}

# ------------------------------------------------------------------ data
def fetch(user):
    req = urllib.request.Request(f"https://github.com/users/{user}/contributions",
                                 headers={"User-Agent": "notebook-stats (+github actions)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")

def parse(page):
    counts = {}
    for m in re.finditer(r'<tool-tip[^>]*\bfor="([^"]+)"[^>]*>\s*(No|[\d,]+) contributions?\b', page):
        counts[m.group(1)] = 0 if m.group(2) == "No" else int(m.group(2).replace(",", ""))
    days = []
    for m in re.finditer(r"<td\b[^>]*ContributionCalendar-day[^>]*>", page):
        tag = m.group(0)
        date = re.search(r'data-date="([\d-]+)"', tag)
        did = re.search(r'\bid="([^"]+)"', tag)
        lvl = re.search(r'data-level="(\d)"', tag)
        if not (date and did and lvl):
            continue
        days.append((dt.date.fromisoformat(date.group(1)), counts.get(did.group(1), 0), int(lvl.group(1))))
    days.sort()
    if len(days) < 300:
        raise SystemExit(f"calendar looks incomplete ({len(days)} days), keeping the previous card")
    total = re.search(r"([\d,]+)\s+contributions?\s+in the last year", page)
    total = int(total.group(1).replace(",", "")) if total else sum(c for _, c, _ in days)
    return days, total

def streaks(days):
    active = [c > 0 for _, c, _ in days]
    # current: today counts if you've already contributed, otherwise the run up to yesterday still holds
    i = len(days) - 1
    if not active[i]:
        i -= 1
    end, cur = i, 0
    while i >= 0 and active[i]:
        cur += 1; i -= 1
    cur_rng = (days[i + 1][0], days[end][0]) if cur else None
    best, best_rng, run = 0, None, 0
    for k, a in enumerate(active):
        run = run + 1 if a else 0
        if run > best or (run == best and run):
            best, best_rng = run, (days[k - run + 1][0], days[k][0])
    return cur, cur_rng, best, best_rng

def fmt(rng):
    if not rng:
        return "no streak yet"
    a, b = rng
    f = lambda d: d.strftime("%b ") + str(d.day)
    return f(a) if a == b else f"{f(a)} to {f(b)}"

# ------------------------------------------------------------------ drawing helpers
def width(text, font, size):
    w = FONTS[font]["widths"]
    return sum(w.get(c, .55) for c in text) * size

class Svg:
    def __init__(s, w, h, title):
        s.w, s.h, s.title, s.parts, s.defs = w, h, title, [], []
    def add(s, x): s.parts.append(x)
    def text(s, x, y, t, font, size, fill, anchor="start", rot=None, cls="in", delay=0):
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        a += f' transform="rotate({rot} {x:.1f} {y:.1f})"' if rot else ""
        return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{font}" font-size="{size}" fill="{fill}"{a} '
                f'class="{cls}" style="animation-delay:{delay:.2f}s">{H.escape(t)}</text>')
    def render(s):
        faces = "".join(f"@font-face{{font-family:{k};src:url(data:font/woff2;base64,{FONTS[k]['woff2']}) format('woff2')}}" for k in ("H", "M", "MM"))
        css = (".ink{stroke-dasharray:1;animation:ink 1s cubic-bezier(.6,0,.3,1) both}@keyframes ink{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}"
               ".in{animation:in .6s ease both}@keyframes in{from{opacity:0;transform:translateY(5px)}to{opacity:1;transform:none}}"
               ".cell{animation:cell .4s ease both}@keyframes cell{from{opacity:0}to{opacity:1}}"
               "@media (prefers-reduced-motion:reduce){*{animation:none!important}}")
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{s.w}" height="{s.h}" viewBox="0 0 {s.w} {s.h}" role="img" aria-label="{H.escape(s.title)}">'
                f'<title>{H.escape(s.title)}</title><style>{faces}{css}</style><defs>{"".join(s.defs)}</defs>{"".join(s.parts)}</svg>')

def rough_line(r, x1, y1, x2, y2, bow=1.5, j=1.2):
    out, L = [], math.hypot(x2 - x1, y2 - y1) or 1
    for k in range(2):
        jj = j * (1 + k * .6)
        a = (x1 + r.uniform(-jj, jj), y1 + r.uniform(-jj, jj)); b = (x2 + r.uniform(-jj, jj), y2 + r.uniform(-jj, jj))
        nx, ny = -(b[1] - a[1]) / L, (b[0] - a[0]) / L
        off = r.uniform(-bow, bow) * (1 + L / 400)
        mx, my = (a[0] + b[0]) / 2 + nx * off, (a[1] + b[1]) / 2 + ny * off
        out.append(f"M{a[0]:.1f} {a[1]:.1f} Q{mx:.1f} {my:.1f} {b[0]:.1f} {b[1]:.1f}")
    return out

def curve(r, pts, j=1.0):
    pts = [(x + r.uniform(-j, j), y + r.uniform(-j, j)) for x, y in pts]
    d = f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        d += (f" C{p1[0]+(p2[0]-p0[0])/6:.1f} {p1[1]+(p2[1]-p0[1])/6:.1f} "
              f"{p2[0]-(p3[0]-p1[0])/6:.1f} {p2[1]-(p3[1]-p1[1])/6:.1f} {p2[0]:.1f} {p2[1]:.1f}")
    return [d]

def head(r, tip, frm, size=10):
    ang = math.atan2(tip[1] - frm[1], tip[0] - frm[0]); out = []
    for sgn in (-1, 1):
        a = ang + math.pi + sgn * .5
        out += rough_line(r, tip[0], tip[1], tip[0] + math.cos(a) * size, tip[1] + math.sin(a) * size, .4, .5)[:1]
    return out

def pen(paths, color, w=2, delay=0, op=1):
    return "".join(
        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{w if i % 2 == 0 else w*.7:.2f}" stroke-linecap="round" '
        f'opacity="{op if i % 2 == 0 else op*.75:.2f}" pathLength="1" class="ink" style="animation-delay:{delay + i*.06:.2f}s"/>'
        for i, d in enumerate(paths))

# ------------------------------------------------------------------ card
def card(theme, days, total, cur, cur_rng, best, best_rng, updated):
    t = PAL[theme]
    W, Hh = 840, 158
    r = random.Random(5)
    s = Svg(W, Hh, f"{total} contributions in the last year. Current streak {cur} days ({fmt(cur_rng)}). "
                   f"Longest streak {best} days ({fmt(best_rng)}). Updated {updated}.")
    s.defs.append(f'<pattern id="dg" width="16" height="16" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="{t["dots"]}"/></pattern>')
    s.add(f'<rect x="3" y="3" width="{W-6}" height="{Hh-6}" rx="16" fill="{t["paper"]}"/><rect x="3" y="3" width="{W-6}" height="{Hh-6}" rx="16" fill="url(#dg)"/>')
    border = []
    for (a, b, c, d) in [(7, 5, W - 6, 7), (W - 5, 5, W - 7, Hh - 6), (W - 5, Hh - 6, 6, Hh - 5), (6, Hh - 4, 5, 6)]:
        border += rough_line(r, a, b, c, d, 1.8, 1.4)
    s.add(pen(border, t["ink"], 1.5, 0, .5))

    # title row
    s.add(s.text(34, 56, "the receipts", "H", 40, t["ink"]))
    tw = width("the receipts", "H", 40)
    s.add(pen(rough_line(r, 36, 66, 34 + tw, 63, 2, 1), t["stroke"], 2.6, .3))
    s.add(s.text(W - 36, 54, f"// updated {updated}", "M", 12, t["muted"], anchor="end", delay=.2))

    # three numbers in one row: big handwritten figure, label and dates beside it
    blocks = [(str(total), "contributions", "last 12 months", t["ink"]),
              (str(cur), "day streak", fmt(cur_rng), t["accent"]),
              (str(best), "longest streak", fmt(best_rng), t["ink"])]
    col = (W - 72) / 3
    for i, (num, lab, sub, c) in enumerate(blocks):
        x = 36 + i * col
        nw = width(num, "H", 60)
        s.add(s.text(x - 2, 128, num, "H", 60, c, delay=.25 + i * .1))
        s.add(s.text(x + nw + 12, 108, lab, "MM", 12.5, t["ink"], delay=.35 + i * .1))
        s.add(s.text(x + nw + 12, 127, sub, "M", 11, t["muted"], delay=.4 + i * .1))
        if i == 1:
            sx = x + nw + 12
            note = "still going!" if cur and days[-1][1] > 0 else ("ship something today" if cur else "start one today")
            s.add(s.text(sx + 4, 84, note, "H", 21, t["note"], rot=-4, delay=1.4))
            arc = [(sx, 76), (sx - 10, 80), (sx - 18, 90)]
            s.add(pen(curve(r, arc, .4) + head(r, arc[-1], arc[-2], 7), t["note"], 1.5, 1.6))
    return s.render()

def main():
    if "--html" in sys.argv:
        page = open(sys.argv[sys.argv.index("--html") + 1], encoding="utf-8").read()
    else:
        page = fetch(USER)
    days, total = parse(page)
    cur, cur_rng, best, best_rng = streaks(days)
    try:
        from zoneinfo import ZoneInfo
        now = dt.datetime.now(ZoneInfo("Africa/Cairo"))
    except Exception:
        now = dt.datetime.utcnow()
    updated = now.strftime("%b ") + str(now.day) + now.strftime(", %Y")
    os.makedirs(OUT, exist_ok=True)
    for theme in PAL:
        with open(os.path.join(OUT, f"notebook-stats-{theme}.svg"), "w", encoding="utf-8") as f:
            f.write(card(theme, days, total, cur, cur_rng, best, best_rng, updated))
    print(f"total={total} streak={cur} ({fmt(cur_rng)}) longest={best} ({fmt(best_rng)}) last_day={days[-1][0]}")

if __name__ == "__main__":
    main()
