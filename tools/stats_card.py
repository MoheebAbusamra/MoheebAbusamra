"""Draws the "receipts" card: a printed receipt of contributions and streaks for the profile README from the public contribution calendar.

Runs in GitHub Actions (see .github/workflows/notebook-stats.yml). Standard library only.
Reads the same calendar your profile shows, so the numbers always match it.

    python3 tools/stats_card.py                # fetch and write both SVGs
    python3 tools/stats_card.py --html page.html   # use a saved calendar page instead
"""
import datetime as dt
import html as H
import hashlib, json, math, os, random, re, sys, urllib.request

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
    css_extra = ""
    roll_dists = None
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
               "@media (prefers-reduced-motion:reduce){*{animation:none!important}}" + s.css_extra)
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


ROLL_STEPS = 12   # how many digits each wheel passes before it settles
CYCLE = 14.0      # seconds: print, roll, stay readable, drop away, print again
PRINT_START, PRINT_LEN = .6, 2.4

def rolling(s, val, right_x, y, font, size, col, idx):
    """Right-aligned value whose digits spin like an odometer and settle on the real number.
    Letters (like DAYS) stay put; each digit wheel to the right spins a little longer."""
    if s.roll_dists is None:
        s.roll_dists = set()
    lh = round(size * 1.35)
    dist = lh * (ROLL_STEPS - 1)
    x0 = right_x - width(val, font, size)
    cid = f"roll{idx}"
    s.defs.append(f'<clipPath id="{cid}"><rect x="{x0-2:.1f}" y="{y - size * .86:.1f}" width="{width(val, font, size)+4:.1f}" height="{size * .86 + 3:.1f}"/></clipPath>')
    out = [f'<g clip-path="url(#{cid})">']
    start = PRINT_LEN + .25 + idx * .22          # seconds into the cycle
    digits = [c for c in val if c.isdigit()]
    seen = 0
    for i, ch in enumerate(val):
        x = x0 + width(val[:i], font, size)
        if not ch.isdigit():
            out.append(f'<text x="{x:.1f}" y="{y}" font-family="{font}" font-size="{size}" fill="{col}">{H.escape(ch)}</text>')
            continue
        target = int(ch)
        seen += 1
        dur = 1.0 + (seen - 1) * .35
        strip = "".join(
            f'<text x="{x:.1f}" y="{y - (ROLL_STEPS - 1 - k) * lh}" font-family="{font}" font-size="{size}" fill="{col}">{(target - (ROLL_STEPS - 1 - k)) % 10}</text>'
            for k in range(ROLL_STEPS))
        a, b = start / CYCLE * 100, (start + dur) / CYCLE * 100
        name = f"r{dist}_{int(a*10)}_{int(b*10)}"
        s.roll_dists.add((name, dist, a, b))
        out.append(f'<g style="animation:{name} {CYCLE}s {PRINT_START}s infinite both">{strip}</g>')
    out.append("</g>")
    return "".join(out)

# ------------------------------------------------------------------ card
def card(theme, info):
    t = PAL[theme]
    W, Hh = 840, 314
    r = random.Random(5)
    total, cur, cur_rng, best, best_rng = info["total"], info["cur"], info["cur_rng"], info["best"], info["best_rng"]
    s = Svg(W, Hh, f"Receipt: {total} contributions in the last year, {info['active']} active days, "
                   f"current streak {cur} days ({fmt(cur_rng)}), longest streak {best} days ({fmt(best_rng)}). Printed {info['printed']}.")
    s.defs.append(f'<pattern id="dg" width="16" height="16" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="{t["dots"]}"/></pattern>')
    s.add(f'<rect x="3" y="3" width="{W-6}" height="{Hh-6}" rx="16" fill="{t["paper"]}"/><rect x="3" y="3" width="{W-6}" height="{Hh-6}" rx="16" fill="url(#dg)"/>')
    border = []
    for (a, b, c, d) in [(7, 5, W - 6, 7), (W - 5, 5, W - 7, Hh - 6), (W - 5, Hh - 6, 6, Hh - 5), (6, Hh - 4, 5, 6)]:
        border += rough_line(r, a, b, c, d, 1.8, 1.4)
    s.add(pen(border, t["ink"], 1.5, 0, .5))

    # ---- left page: handwritten summary
    s.add(s.text(34, 58, "the receipts", "H", 42, t["ink"]))
    tw = width("the receipts", "H", 42)
    s.add(pen(rough_line(r, 36, 69, 34 + tw, 66, 2, 1), t["stroke"], 2.6, .3))
    s.add(s.text(34, 132, f"{total} contributions", "H", 38, t["ink"], delay=.4))
    s.add(s.text(34, 174, f"& a {cur}-day streak" if cur else "& a fresh start", "H", 38, t["accent"], delay=.55))

    # ---- the receipt, printing out of a slot
    rx0, rw = 452, 352
    slot_y = 22
    ink, faint = "#1A1617", "#7A6E70"
    paper = "#FFFDF8"
    rows = []      # (y, left, right, font, size, color, kind)
    y = 70
    rows.append((y, "MOHEEB ABUSAMRA", None, "MM", 14, ink, "center")); y += 18
    rows.append((y, f"CAIRO, EG  |  {info['printed'].upper()}", None, "M", 10.5, faint, "center")); y += 14
    rows.append((y, None, None, None, None, None, "dash")); y += 22
    items = [("ACTIVE DAYS", str(info["active"])),
             ("CURRENT STREAK", f"{cur} DAYS"),
             ("LONGEST STREAK", f"{best} DAYS")]
    streak_y = None
    for lab, val in items:
        rows.append((y, lab, val, "M", 12, ink, "item"))
        if lab == "CURRENT STREAK":
            streak_y = y
        y += 21
    y -= 4
    rows.append((y, None, None, None, None, None, "dash")); y += 24
    rows.append((y, "TOTAL CONTRIBUTIONS", str(total), "MM", 14.5, ink, "item")); y += 12
    rows.append((y, None, None, None, None, None, "double")); y += 22
    rows.append((y, "THANK YOU, COME AGAIN", None, "MM", 11, ink, "center")); y += 10
    bar_y = y
    y += 30
    bottom = y + 8

    body = []
    # paper with a torn zigzag bottom
    zz, step = [], 8
    x = rx0
    up = True
    while x < rx0 + rw:
        zz.append(f"L{x:.1f} {bottom - (0 if up else 6)}")
        x += step; up = not up
    zz.append(f"L{rx0+rw} {bottom}")
    body.append(f'<path d="M{rx0} {slot_y+6} H{rx0+rw} V{bottom} {" ".join(reversed(zz))} Z" fill="{paper}"/>')
    roll_i = 0
    for (yy, lab, val, font, size, col, kind) in rows:
        cx = rx0 + rw / 2
        if kind == "center":
            body.append(f'<text x="{cx}" y="{yy}" font-family="{font}" font-size="{size}" fill="{col}" text-anchor="middle">{H.escape(lab)}</text>')
        elif kind == "item":
            lx, rxx = rx0 + 22, rx0 + rw - 22
            body.append(f'<text x="{lx}" y="{yy}" font-family="{font}" font-size="{size}" fill="{col}">{H.escape(lab)}</text>')
            body.append(rolling(s, val, rxx, yy, font, size, col, roll_i))
            roll_i += 1
            a = lx + width(lab, font, size) + 8
            b = rxx - width(val, font, size) - 8
            if b > a:
                body.append(f'<path d="M{a:.1f} {yy-3} H{b:.1f}" stroke="{ink}" stroke-width="1.2" stroke-dasharray="1 4" stroke-linecap="round" opacity=".45"/>')
        elif kind == "dash":
            body.append(f'<path d="M{rx0+18} {yy} H{rx0+rw-18}" stroke="{ink}" stroke-width="1" stroke-dasharray="5 4" opacity=".55"/>')
        elif kind == "double":
            body.append(f'<path d="M{rx0+18} {yy} H{rx0+rw-18} M{rx0+18} {yy+4} H{rx0+rw-18}" stroke="{ink}" stroke-width="1" opacity=".7"/>')
    # barcode, the same for every print (derived from the username)
    digest = hashlib.sha256(USER.encode()).digest()
    bx = rx0 + 70
    for k, byte in enumerate(digest):
        w = 1 + byte % 3
        if bx + w > rx0 + rw - 70:
            break
        if k % 2 == 0:
            body.append(f'<rect x="{bx}" y="{bar_y}" width="{w}" height="26" fill="{ink}"/>')
        bx += w + 1 + (byte >> 4) % 2
    rh = bottom - slot_y
    s.defs.append(f'<clipPath id="below"><rect x="{rx0-20}" y="{slot_y+6}" width="{rw+40}" height="{Hh}"/></clipPath>'
                  f'<filter id="rs" x="-10%" y="-5%" width="120%" height="120%"><feDropShadow dx="0" dy="6" stdDeviation="7" flood-color="#000" flood-opacity="{.12 if theme == "light" else .5}"/></filter>')
    s.add(f'<g clip-path="url(#below)"><g filter="url(#rs)" style="animation:print {CYCLE}s {PRINT_START}s infinite both">{"".join(body)}</g></g>')
    # the printer slot it comes out of
    s.add(f'<rect x="{rx0-16}" y="{slot_y}" width="{rw+32}" height="12" rx="6" fill="{ink if theme == "light" else "#0B0809"}"/>'
          f'<rect x="{rx0-6}" y="{slot_y+5}" width="{rw+12}" height="2.5" rx="1.2" fill="#000" opacity=".55"/>')
    p_end = PRINT_LEN / CYCLE * 100
    drop_a, drop_b = (CYCLE - 2.0) / CYCLE * 100, (CYCLE - .9) / CYCLE * 100
    s.css_extra = (
        "@keyframes print{"
        f"0%{{transform:translateY(-{rh}px);opacity:1;animation-timing-function:steps(12,end)}}"
        f"{p_end:.2f}%{{transform:translateY(0);opacity:1}}"
        f"{drop_a:.2f}%{{transform:translateY(0);opacity:1;animation-timing-function:cubic-bezier(.55,0,.85,.35)}}"
        f"{drop_b:.2f}%{{transform:translateY({Hh}px) rotate(3deg);opacity:0}}"
        f"{drop_b+.01:.2f}%{{transform:translateY(-{rh}px);opacity:1}}"
        f"100%{{transform:translateY(-{rh}px);opacity:1}}}}"
        + "".join(
            f"@keyframes {n}{{0%{{transform:translateY({d}px)}}{a:.2f}%{{transform:translateY({d}px);animation-timing-function:cubic-bezier(.2,.7,.2,1)}}"
            f"{b:.2f}%{{transform:translateY(0)}}100%{{transform:translateY(0)}}}}"
            for n, d, a, b in sorted(s.roll_dists)))

    # ---- a note pointing at the streak line
    if streak_y:
        note = "still going!" if cur else "next streak loading..."
        nx, ny = 236, streak_y + 46
        s.add(s.text(nx, ny + 22, note, "H", 24, t["note"], rot=-4, delay=3.4))
        sx = nx + width(note, "H", 24) + 8
        ex_ = rx0 - 10
        arc = [(sx, ny + 14), ((sx + ex_) / 2, ny - 2), (ex_, streak_y - 4)]
        s.add(pen(curve(r, arc, .6) + head(r, arc[-1], arc[-2], 9), t["note"], 1.8, 3.6))
    return s.render()

def main():
    if "--html" in sys.argv:
        page = open(sys.argv[sys.argv.index("--html") + 1], encoding="utf-8").read()
    else:
        page = fetch(USER)
    days, total = parse(page)
    cur, cur_rng, best, best_rng = streaks(days)
    bd = max(days, key=lambda x: (x[1], x[0]))
    try:
        from zoneinfo import ZoneInfo
        now = dt.datetime.now(ZoneInfo("Africa/Cairo"))
    except Exception:
        now = dt.datetime.utcnow()
    info = dict(total=total, cur=cur, cur_rng=cur_rng, best=best, best_rng=best_rng,
                active=sum(1 for _, c, _ in days if c > 0), best_day=bd[0], best_day_n=bd[1],
                today_n=days[-1][1], printed=now.strftime("%b ") + str(now.day) + now.strftime(" %Y  %H:%M"))
    os.makedirs(OUT, exist_ok=True)
    for theme in PAL:
        with open(os.path.join(OUT, f"notebook-stats-{theme}.svg"), "w", encoding="utf-8") as f:
            f.write(card(theme, info))
    print(f"total={total} active={info['active']} best_day={bd[0]}:{bd[1]} streak={cur} ({fmt(cur_rng)}) longest={best} ({fmt(best_rng)})")

if __name__ == "__main__":
    main()
