#!/usr/bin/env python3
"""Builds the picture that is my README.

A wall of 53 by 7 lights spells WHOISALDO, then plays back my last year on
GitHub, and lights my cars either way (stage.py). Under it are my own words,
which are read from the picture's alt text in README.md, so that is the only
place to edit them.

  python3 scripts/title/build.py               what the daily workflow runs
  python3 scripts/title/build.py --cars DIR    also re-render the room with
                                               Blender, on a Mac
  python3 scripts/title/build.py --signs       same for the company signs

Light adds up, so the room is rendered once per light and once per week of the
wall, and a day's picture is only a weighted sum. DIR holds ali-s4.glb and
ali-s6.glb from the Portfolio repo. Needs numpy, pillow, fonttools and brotli.
"""
import argparse
import base64
import datetime as dt
import html
import io
import json
import math
import pathlib
import re
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from fontTools.ttLib import TTFont

USER = "whoisaldo"
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLATES, WORK, OUT = HERE / "plates", ROOT / ".work", ROOT / "live"
FONTS = {"C": "chakra-petch-latin-700-normal.woff2", "B": "barlow-latin-400-normal.woff2"}
LIGHTS = ("base", "who", "is", "aldo", "s4", "s6")
BRIGHT = ("deeply architected systems", "Philips and AWS", "540 whp", "Virtual Link")
VOLT, BONE, TEXT, DIM = "#fcee0a", "#f4f2ea", "#b4b2ab", "#8f8d87"
SIGNS = {"Amazon Web Services": "aws", "Philips": "philips", "Pinnatec Auto": "pinnatec", "Pawtograder": "pawtograder",
         "Top Choice Realty": "topchoice", "Northeastern University": "northeastern"}
SIGN = (300, 270, 198)   # a sign's picture: width, height, and where it meets the floor
HALO = ((14, .3), (60, .6))   # blur in pixels, strength
LOOP = 19  # seconds
LEVELS = (0, .05, .13, .3, .6, 1)   # how much light a tile gives, by how busy the day was
RGB = np.array((.973, .855, .003))   # #fcee0a, linear
LAYOUT = {
    "wide": dict(W=880, scene=540, scale=2, weeks=1.25, wall=(41.33, 50.45, 15.095), top=506, x=42, w=381, gutter=34, size=17, lead=26, hello=43.5, across=3, sign=1.5, hs=15.5),
    "phone": dict(W=390, scene=340, scale=3, weeks=2, wall=(15.65, 47.01, 6.791), top=338, x=22, w=346, gutter=0, size=19.5, lead=29.5, hello=29, across=2, sign=1.12, hs=16),
}


def calendar():
    """{date: count} for each day on the public contribution graph."""
    req = urllib.request.Request(f"https://github.com/users/{USER}/contributions", headers={"User-Agent": f"{USER}-readme"})
    with urllib.request.urlopen(req, timeout=30) as r:
        page = r.read().decode()
    dates = {i: d for d, i in re.findall(r'data-date="(\d{4}-\d\d-\d\d)"[^>]*id="([^"]+)"', page)}
    days = {}
    for i, n in re.findall(r'for="([^"]+)"[^>]*>(No|[\d,]+) contributions? on', page):
        days[dates[i]] = 0 if n == "No" else int(n.replace(",", ""))
    if len(days) < 365 or len(days) != len(dates):
        raise SystemExit("contribution graph: markup changed, keeping the old picture")
    return days


def tiles():
    """{(week, day): level 1 to 5}, this week in the last column."""
    days = {dt.date.fromisoformat(d): n for d, n in calendar().items()}
    first = min(days)
    first -= dt.timedelta(days=(first.weekday() + 1) % 7)
    last, peak = (max(days) - first).days // 7, max(days.values())
    out = {}
    for d, n in days.items():
        week = (d - first).days // 7 - last + 52
        if n and week >= 0:
            out[week, (d.weekday() + 1) % 7] = min(5, 1 + int(5 * math.log1p(n) / math.log1p(peak)))
    return out


# -------------------------------------------------------------------- room

def render(crop, layer, out, cars, scale, samples):
    subprocess.run(["blender", "-b", "-t", "2", "--factory-startup", "--python-exit-code", "1", "--python", str(HERE / "stage.py"), "--",
                    "--gpu", "--crop", crop, "--layer", layer, *(["--cars", cars] if cars else []), "--scale", str(scale), "--samples", str(samples),
                    "--out", str(out)], check=True, stdout=subprocess.DEVNULL)


def stand(name):
    """Render one sign, and let its light run out before the edges of its picture."""
    raw = WORK / f"{name}.png"
    render("sign", name, raw, None, 3, 128)
    im = Image.open(raw).convert("RGB")
    v = np.asarray(im).astype(float)
    h, w, _ = v.shape
    for r, a in HALO:
        v = 255 - (255 - v) * (1 - a * np.asarray(im.filter(ImageFilter.GaussianBlur(r))) / 255)
    x, y = np.abs(np.linspace(-1, 1, w)), np.linspace(0, 1, h)
    v *= (np.clip((1 - x) / .35, 0, 1)[None] * np.clip((.985 - y) / .24, 0, 1)[:, None])[..., None]
    Image.fromarray(v.astype(np.uint8)).save(PLATES / "signs" / f"{name}.webp", quality=84, method=6)


def pack(crop):
    """The 53 weeks as one sheet of square roots, each scaled to its own peak."""
    files = sorted((WORK / "weeks" / crop).glob("*.png"))
    assert len(files) == 53
    sheet, peaks = None, []
    for i, f in enumerate(files):
        v = np.asarray(Image.open(f)).astype(float) / 65535
        v = np.where(v <= .04045, v / 12.92, ((v + .055) / 1.055) ** 2.4) * 16
        h, w = v.shape
        _, top, pitch = LAYOUT[crop]["wall"]
        v[:round((top + 7 * pitch) * w / LAYOUT[crop]["W"])] = 0   # the wall itself is drawn by lit()
        if sheet is None:
            sheet = np.zeros((7 * h, 8 * w), np.uint8)
        peaks.append(round(float(v.max()), 5))
        r, c = divmod(i, 8)
        sheet[r * h:r * h + h, c * w:c * w + w] = np.round(np.sqrt(v / v.max()) * 255)
    Image.fromarray(sheet).save(PLATES / crop / "weeks.webp", quality=88, method=6)
    (PLATES / crop / "weeks.json").write_text(json.dumps({"size": [w, h], "peaks": peaks}))


def lit(crop, wall):
    """The room by the light of the last year, and the wall's own glow."""
    meta = json.loads((PLATES / crop / "weeks.json").read_text())
    (w, h), peaks = meta["size"], meta["peaks"]
    sheet = np.asarray(Image.open(PLATES / crop / "weeks.webp").convert("L")).astype(np.float32) / 255
    room = np.zeros((h, w), np.float32)
    for week in range(53):
        light = sum(LEVELS[wall.get((week, d), 0)] for d in range(7)) / 7
        if light:
            r, c = divmod(week, 8)
            room += light * peaks[week] * sheet[r * h:r * h + h, c * w:c * w + w] ** 2
    k = w / LAYOUT[crop]["W"]
    halo = Image.new("L", (w, h))
    draw = ImageDraw.Draw(halo)
    for x, y, size, level in boxes(crop, wall):
        draw.rectangle([x * k, y * k, (x + size) * k, (y + size) * k], fill=round(255 * LEVELS[level]))
    glow = sum(a * np.asarray(halo.filter(ImageFilter.GaussianBlur(r * k))).astype(np.float32) / 255 for r, a in ((4, .05), (16, .03)))
    v = np.clip((room + glow)[..., None] * RGB, 0, 1)
    v = np.where(v <= .0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - .055)
    out = io.BytesIO()
    Image.fromarray(np.round(v * 255).astype(np.uint8)).save(out, "WEBP", quality=84, method=6)
    return out.getvalue()


def boxes(crop, wall):
    x0, y0, pitch = LAYOUT[crop]["wall"]
    for (week, d), level in sorted(wall.items()):
        yield x0 + week * pitch, y0 + d * pitch, pitch * .82, level


# ------------------------------------------------------------------- words

def words():
    """Paragraphs and history lines, from the alt text."""
    # The link icons have alt text too. Identify the biography by its history
    # section so it can move anywhere in the README.
    for alt in re.findall(r'\balt="([^"]+)"', (ROOT / "README.md").read_text()):
        lines = [x.strip() for x in html.unescape(alt).splitlines() if x.strip()]
        if "History:" in lines:
            at = lines.index("History:")
            return lines[1:at], [x.split(" | ") for x in lines[at + 1:]]
    raise ValueError("Missing biography and History section in README.md")


def data(b):
    return base64.b64encode(b if isinstance(b, bytes) else b.read_bytes()).decode()


class Type:
    def __init__(self):
        self.f = {}
        for k, name in FONTS.items():
            t = TTFont(ROOT / "assets/fonts" / name)
            self.f[k] = (t.getBestCmap(), t["hmtx"], t["head"].unitsPerEm)

    def width(self, s, font, size):
        cmap, hmtx, em = self.f[font]
        w = 0
        for c in s:
            if ord(c) in cmap:
                w += hmtx[cmap[ord(c)]][0] / em
            elif ord(c) > 0x2100 and ord(c) not in (0x200d, 0x2642, 0xfe0f):   # an emoji, once per sequence
                w += 1.3
        return w * size

    def wrap(self, s, font, size, width):
        s = re.sub(r" (?=[^\x00-\u2100])", "\u00a0", s)   # an emoji stays with the word before it
        lines, line = [], ""
        for word in s.split(" "):
            new = f"{line} {word}".strip()
            if line and self.width(new, font, size) > width:
                lines.append(line)
                line = word
            else:
                line = new
        return lines + [line]


def paragraph(o, lines, x, y, size, lead):
    """Body text, with the phrases that matter turned up."""
    text = " ".join(lines)
    lit = [False] * len(text)
    for b in BRIGHT:
        i = text.find(b)
        if i >= 0:
            lit[i:i + len(b)] = [True] * len(b)
    at = 0
    for line in lines:
        runs, i = [], 0
        while i < len(line):
            j = i
            while j < len(line) and lit[at + j] == lit[at + i]:
                j += 1
            runs.append(f'<tspan fill="{BONE}">{html.escape(line[i:j])}</tspan>' if lit[at + i] else html.escape(line[i:j]))
            i = j
        o.append(f'<text class="b" xml:space="preserve" x="{x}" y="{y:.1f}" font-size="{size}" fill="{TEXT}">{"".join(runs)}</text>')
        at += len(line) + 1
        y += lead
    return y


def lettering(o, L, t):
    """My words. Returns where they end."""
    paras, _ = words()
    hello, rest = re.match(r"(.*?Aldo\.) (.*)", paras[0]).groups()
    gap, x, wide = L["lead"] * .55, L["x"], L["gutter"]
    y = L["top"] + L["hello"]
    for line in [hello] if wide else re.match(r"(.*?Ali,) (.*)", hello).groups():
        o.append(f'<text class="c" x="{x}" y="{y:.1f}" font-size="{L["hello"]}" fill="{BONE}">{html.escape(line)}</text>')
        y += L["hello"] * 1.12
    top = y = y + gap * .3
    ends = []
    for i, s in enumerate([rest, *paras[1:-1]]):
        if wide and i == 2:   # the cars get the second column
            ends.append(y)
            x, y = x + L["w"] + wide, top
        y = paragraph(o, t.wrap(s, "B", L["size"], L["w"]), x, y, L["size"], L["lead"]) + gap
    return max(ends + [y])


def signs(o, lights, L, t, y):
    """Where I've worked: each logo standing on the floor as a light, over what I did there."""
    paras, history = words()
    jobs = {}
    for role, org, when in history:
        jobs.setdefault(org, []).append((role, when))
    n, size, k = L["across"], L["hs"], L["sign"]
    w, h, foot = (v * k for v in SIGN)
    pitch = (L["W"] - 2 * L["x"]) / n
    row_top, bottom = y, y
    for i, (org, roles) in enumerate(jobs.items()):
        if i % n == 0:
            row_top = bottom
        cx = L["x"] + pitch * (i % n + .5)
        lights.append(f'<image class="sign" style="animation-delay:{2.9 + i * .22:.2f}s,{8 + i * .13:.2f}s" x="{cx - w / 2:.1f}" y="{row_top - 84 * k:.1f}" width="{w:.1f}" '
                      f'height="{h:.1f}" href="data:image/webp;base64,{data(PLATES / "signs" / (SIGNS[org] + ".webp"))}"/>')
        ty = row_top + foot - 84 * k + 62 * k
        for font, fill, fs, text in [("C", BONE, size, org)] + [r for role, when in roles for r in (("B", TEXT, size, role), ("B", DIM, size * .9, when))]:
            for line in t.wrap(text, font, fs, pitch - 10):
                o.append(f'<text class="{font.lower()}" x="{cx:.1f}" y="{ty:.1f}" font-size="{fs:.1f}" fill="{fill}" text-anchor="middle">{html.escape(line)}</text>')
                ty += size * 1.28
            if fill == DIM:
                ty += size * .5
        bottom = max(bottom, ty + size * .4)
    y = bottom + L["lead"] * .6
    for line in t.wrap(paras[-1], "B", L["size"], L["W"] - 2 * L["x"]):
        o.append(f'<text class="b" x="{L["W"] / 2}" y="{y:.1f}" font-size="{L["size"]}" fill="{BONE}" text-anchor="middle">{html.escape(line)}</text>')
        y += L["lead"]
    # The whole illustration links to the portfolio. Keep the destination
    # visible below the pointing hand even when the links are above the art.
    o.append(f'<text class="c" x="{L["W"] / 2}" y="{y:.1f}" font-size="{L["size"]}" fill="{VOLT}" text-anchor="middle">aliyounes.dev</text>')
    return y + L["lead"]


# ----------------------------------------------------------------- picture

def cue(name, *spans):
    """Keyframes that hold a light on between the given seconds, with a stutter as it strikes."""
    k = ["0%{opacity:0}"]
    pct = lambda s: f"{s / LOOP * 100:.2f}%"
    for a, b in spans:
        for s, v in ((a - .01, 0), (a, .8), (a + .07, .8), (a + .08, .15), (a + .16, .15), (a + .2, 1), (b, 1), (b + .12, 0)):
            k.append(f"{pct(s)}{{opacity:{v}}}")
    return f"@keyframes {name}{{{''.join(k)}to{{opacity:0}}}}.{name}{{animation:{name} {LOOP}s linear infinite}}"


def shade(level):
    v = LEVELS[level] * RGB
    v = np.where(v <= .0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - .055)
    return "#" + "".join(f"{round(c * 255):02x}" for c in v)


def picture(crop, t, wall):
    L = LAYOUT[crop]
    W, S = L["W"], L["scene"]
    body, lights = [], []
    H = round(signs(body, lights, L, t, lettering(body, L, t)) + 8)
    cut = 16
    img = lambda f, cls="": (f'<image{f" class={chr(34)}{cls}{chr(34)}" if cls else ""} width="{W}" height="{S}" preserveAspectRatio="none" '
                             f'href="data:image/webp;base64,{data(f)}"/>')
    rects = "".join(f'<rect x="{x:.1f}" y="{y:.1f}" width="{s:.1f}" height="{s:.1f}" rx="{s * .16:.1f}" fill="{shade(level)}"/>' for x, y, s, level in boxes(crop, wall))
    plate = lambda n: PLATES / crop / f"{n}.webp"
    css = "".join([
        "".join(f"@font-face{{font-family:{k};font-weight:{700 if k == 'C' else 400};src:url(data:font/woff2;base64,{data(ROOT / 'assets/fonts' / n)})}}" for k, n in FONTS.items()),
        ".c{font-family:C,sans-serif;font-weight:700}.b{font-family:B,sans-serif}",
        "image{mix-blend-mode:screen}",
        cue("who", (.5, 11)), cue("is", (1, 11.05)), cue("aldo", (1.5, 11.1)), cue("s4", (2.4, 18)), cue("s6", (2.75, 18.1)),
        f"@keyframes year{{0%,{11.3 / LOOP * 100:.2f}%{{opacity:0}}{11.31 / LOOP * 100:.2f}%,{17.9 / LOOP * 100:.2f}%{{opacity:1}}{18 / LOOP * 100:.2f}%,to{{opacity:0}}}}",
        f"@keyframes play{{0%,{11.3 / LOOP * 100:.2f}%{{transform:translateX(-{W * 1.15:.0f}px)}}{14.6 / LOOP * 100:.2f}%,to{{transform:none}}}}",
        f".year{{opacity:0;animation:year {LOOP}s linear infinite}}.play{{animation:play {LOOP}s cubic-bezier(.45,0,.4,1) infinite}}",
        "@keyframes rise{from{opacity:.16}}.rise{animation:rise 1.4s 2.5s ease-out backwards}",
        "@keyframes strike{0%{opacity:.07}5%,30%{opacity:.8}35%,60%{opacity:.15}80%,to{opacity:1}}"
        "@keyframes hum{0%,2.4%,to{opacity:1}.8%{opacity:.3}1.4%{opacity:.9}1.8%{opacity:.45}}"
        ".sign{animation:strike .3s linear backwards,hum 9s linear infinite}",
        "@media(prefers-reduced-motion:reduce){*{animation:none!important}}",
    ])
    return "".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}"><defs><style>{css}</style>',
        f'<clipPath id="cut"><path d="M{cut} 0H{W}V{H - cut}L{W - cut} {H}H0V{cut}Z"/></clipPath>',
        '<linearGradient id="fade" x2="0" y2="1"><stop offset="0" stop-opacity="0"/><stop offset=".75" stop-opacity=".94"/><stop offset="1"/></linearGradient>',
        '<linearGradient id="edge"><stop offset=".86" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>',
        f'<mask id="wipe" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{S}"><rect class="play" width="{W * 1.17:.0f}" height="{S}" fill="url(#edge)"/></mask>',
        f'</defs><g clip-path="url(#cut)"><rect width="{W}" height="{H}"/><g style="isolation:isolate"><rect width="{W}" height="{S}"/>',
        img(plate("base")), *(img(plate(n), n) for n in LIGHTS[1:]),
        f'<g class="year" style="mix-blend-mode:screen"><g mask="url(#wipe)">{img(lit(crop, wall))}{rects}</g></g></g>',
        f'<rect y="{S * .74:.0f}" width="{W}" height="{S * .26 + 1:.0f}" fill="url(#fade)"/>',
        f'<g style="isolation:isolate">{"".join(lights)}</g><g class="rise">{"".join(body)}</g></g></svg>',
    ])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cars", help="render the room again")
    p.add_argument("--signs", nargs="*", metavar="NAME", help="render the company signs again, or just these")
    a = p.parse_args()
    OUT.mkdir(exist_ok=True)
    if a.signs is not None:
        for d in (WORK, PLATES / "signs"):
            d.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(stand, a.signs or SIGNS.values()))
    wall, t = tiles(), Type()
    for crop, L in LAYOUT.items():
        if a.cars:
            (WORK / "weeks" / crop).mkdir(parents=True, exist_ok=True)
            (PLATES / crop).mkdir(parents=True, exist_ok=True)
            for n in LIGHTS:
                render(crop, n, PLATES / crop / f"{n}.webp", a.cars, L["scale"], 256)
            render(crop, "weeks", WORK / "weeks" / crop, a.cars, L["weeks"], 96)
            pack(crop)
        svg = picture(crop, t, wall)
        (OUT / f"{crop}.svg").write_text(svg)
        print(f"{crop}.svg {len(svg) // 1024} KB")


if __name__ == "__main__":
    main()
