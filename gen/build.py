#!/usr/bin/env python3
"""S-06 SITE TERMINAL (стройплощадка): генерирует SVG для профиля GitHub ituk06.

  python gen/build.py            # всё: шапка, карточки проектов, статистика

Данные тянет из публичного API GitHub и страницы contributions.
GITHUB_TOKEN из окружения (если есть) поднимает лимит запросов.
"""
import base64, datetime as dt, html, io, json, math, os, random, re, urllib.request
from collections import Counter
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "gen" / "fonts"
OUT = ROOT / "assets"
USER = "ituk06"
LOGO = "ITUK"

# люминофор P3 · янтарный; акцент — сигнальный жёлтый строительной техники, hz — чёрный на полосах
P = dict(fg="#ffbf3f", dim="#a0721c", hot="#fff0b8", acc="#f6e400", ink="#0d0a05", inkd="#3a2508", tube="#1c1409",
         hz="#f5c400", grid="#b8862a")
FS, CW, CH, BASE = 16, 9.6, 20, 15  # кегль, ширина и высота клетки, базовая линия

ORGS = []
# описания для карточек; карточки строятся по закреплённым (Pinned) репозиториям профиля.
# ключ без "/" — карточка целой организации (так показывается закреплённый org/.github)
DESC = {
    "ituk06/Ramus_MacOS_DMG": "Unofficial macOS port of {h:Ramus}: IDEF0 and DFD business-process modelling. Ready-made DMG, no JDK needed",
    "ituk06/akemu": "{h:Python} app that types out clipboard text key by key, with a delay between keystrokes",
    "ituk06/CrewUp": "{h:Android} app for finding and organizing local events. Kotlin, Jetpack Compose",
    "ituk06/PrivezKo-Bot": "Delivery-service bot for {h:Telegram} on Aiogram: registration, picking a store and making an order",
    "ituk06/2048_cursed_edition": "Browser puzzle game {h:2048} with technical docs for a software-testing course",
    "ituk06/avrora-input-macos": "{h:Swift} utility that types text character by character into ASO Avrora (ARM_Student) on macOS",
}
FALLBACK_PINS = ["ituk06/Ramus_MacOS_DMG", "ituk06/akemu", "ituk06/CrewUp",
                 "ituk06/PrivezKo-Bot", "ituk06/2048_cursed_edition", "ituk06/avrora-input-macos"]

# наклейки: (колонка левого края, строка центра, текст, наклон в радианах, сид, масштаб)
ZINE = {
    "header": [(19, 16.75, "UNDER CONSTRUCTION", -0.035, 7, 1), (66, 25.3, "HARD HAT AREA", 0.04, 3, 1)],
    "card-Ramus_MacOS_DMG": [(27, 3.9, "SITE PLAN", -0.03, 12, .56)],
    "card-akemu": [(29, 3.9, "DIG IN", 0.05, 5, .6)],
    "card-CrewUp": [(26, 3.9, "CREW ON SITE", -0.04, 9, .56)],
    "card-PrivezKo-Bot": [(29, 3.9, "HAULING", 0.05, 15, .6)],
    "card-2048_cursed_edition": [(27, 3.9, "DEMOLITION", -0.03, 21, .56)],
    "card-avrora-input-macos": [(24, 3.9, "BRICK BY BRICK", 0.04, 8, .54)],
    "stats": [(24, 4.3, "WORK IN PROGRESS", -0.025, 17, .66)],
    "resume": [(44, 16.4, "SITE PASS", -0.03, 11, .6)],
}


# ---------------------------------------------------------------- данные
def get(url, raw=False):
    req = urllib.request.Request(url, headers={"User-Agent": "lz86-profile"})
    tok = os.environ.get("GITHUB_TOKEN")
    if tok and "api.github.com" in url:
        req.add_header("Authorization", f"Bearer {tok}")
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode()
    return body if raw else json.loads(body)


def fetch():
    user = get(f"https://api.github.com/users/{USER}")
    repos = get(f"https://api.github.com/users/{USER}/repos?per_page=100")
    own = [r for r in repos if not r["fork"]]
    prof = get(f"https://github.com/{USER}", raw=True)
    pins = []
    for m in re.finditer(r'href="/([\w.-]+)/([\w.-]+)"[^>]*>(?:(?!</a>).)*?<span class="repo"[^>]*>([^<]+)', prof, re.S):
        if m.group(2) == m.group(3).strip():
            full = m.group(1) if m.group(2) == ".github" else f"{m.group(1)}/{m.group(2)}"
            if full not in pins:
                pins.append(full)
    pins = pins or FALLBACK_PINS
    by_org = {o: get(f"https://api.github.com/orgs/{o}/repos?per_page=100") for o in ORGS}
    for full in pins:
        if "/" not in full and full not in by_org:
            by_org[full] = get(f"https://api.github.com/orgs/{full}/repos?per_page=100")
    org_repos = [r for rs in by_org.values() for r in rs]
    known = {r["full_name"] for r in repos + org_repos}
    extra = [get(f"https://api.github.com/repos/{f}") for f in pins if "/" in f and f not in known]
    page = get(f"https://github.com/users/{USER}/contributions", raw=True)
    days = {}
    for m in re.finditer(r'data-date="([\d-]+)" id="(contribution-day-component-\d+-\d+)" data-level="(\d)"', page):
        days[m.group(2)] = [m.group(1), int(m.group(3)), 0]
    for m in re.finditer(r'for="(contribution-day-component-\d+-\d+)"[^>]*>([^<]*)', page):
        n = re.match(r"(\d+) contribution", m.group(2))
        if m.group(1) in days and n:
            days[m.group(1)][2] = int(n.group(1))
    cal = sorted((d, lvl, n) for d, lvl, n in days.values())
    best = cur = run = 0
    for _, _, n in cal:
        run = run + 1 if n else 0
        best = max(best, run)
    for _, _, n in reversed(cal[:-1] if cal and not cal[-1][2] else cal):
        if not n:
            break
        cur += 1
    langs = Counter(r["language"] for r in own + org_repos if r["language"])
    return dict(
        user=user, repos=repos, own=own, by_name={r["full_name"]: r for r in repos + org_repos + extra}, by_org=by_org, pins=pins,
        cal=cal, total=sum(n for *_, n in cal), best=best, cur=cur,
        stars=sum(r["stargazers_count"] for r in own), langs=langs.most_common(4),
        active_days=sum(1 for *_, n in cal if n), active_share=sum(1 for *_, n in cal if n) / max(1, len(cal)),
        code_share=sum(1 for r in own if r["language"]) / max(1, len(own)),
    )


# ---------------------------------------------------------------- шрифты
def load_font(file, wght=None):
    f = TTFont(FONTS / file)
    if "fvar" in f:
        f = instancer.instantiateVariableFont(f, {"wght": wght or 400})
    return f


def font_face(file, family, text, wght=None):
    f = load_font(file, wght)
    o = subset.Options()
    o.flavor, o.layout_features, o.name_IDs, o.notdef_outline = "woff2", [], [], True
    s = subset.Subsetter(o)
    s.populate(text=text + " ")
    s.subset(f)
    buf = io.BytesIO()
    subset.save_font(f, buf, o)
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"@font-face{{font-family:'{family}';src:url(data:font/woff2;base64,{b64}) format('woff2')}}"


_metrics = {}


def advance(file, wght, ch, size):
    if (file, wght) not in _metrics:
        f = load_font(file, wght)
        _metrics[(file, wght)] = (f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm)
    cmap, hmtx, upm = _metrics[(file, wght)]
    g = cmap.get(ord(ch))
    return hmtx[g][0] / upm * size if g else size * .6


_logo_cache = {}


def logo_bitmap(text, max_w, max_h):
    """Буквы Rubik Mono One → сетка пикселей (1 пиксель = клетка × полклетки)."""
    key = (text, max_w, max_h)
    if key in _logo_cache:
        return _logo_cache[key]
    path = str(FONTS / "RubikMonoOne.ttf")
    size = 200
    while size > 6:
        f = ImageFont.truetype(path, size)
        l, t, r, b = f.getbbox(text)
        if r - l <= max_w and b - t <= max_h:
            break
        size -= 1
    img = Image.new("L", (r - l + 2, b - t + 2), 0)
    ImageDraw.Draw(img).text((-l, -t), text, font=f, fill=255)
    w, h = img.size
    px = img.load()
    grid = [[px[x, y] > 110 for x in range(w)] for y in range(h)]
    grid = [row for row in grid if any(row)]
    cols = [x for x in range(w) if any(row[x] for row in grid)]
    grid = [row[cols[0]:cols[-1] + 1] for row in grid]
    _logo_cache[key] = grid
    return grid


def mix(a, b, t):
    a, b = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * min(1, max(0, t))):02x}" for x, y in zip(a, b))


# ---------------------------------------------------------------- наклейки (зин из вырезанных букв)
ZFONTS = [("Oswald.ttf", 700), ("PlayfairDisplay.ttf", 900), ("RussoOne.ttf", None), ("YesevaOne.ttf", None),
          ("OldStandard-Bold.ttf", None), ("Underdog.ttf", None), ("PressStart2P.ttf", None), ("Neucha.ttf", None),
          ("PTSerif-BoldItalic.ttf", None), ("RubikMonoOne.ttf", None), ("Jura.ttf", 700)]
Z_APPROACH, Z_PRESS = .12, .34   # подлёт и прижатие наклейки, секунды
ZPAL = [("#f2efe6", "#0b0b0b"), ("#f2efe6", "#e3241b"), ("#e3241b", "#f7f4ea"), ("#ff6a10", "#0b0b0b"),
        ("#f5c400", "#0b0b0b"), ("#ff6a10", "#0b0b0b"), ("#0b0b0b", "#f7f4ea"), ("#0b0b0b", "#f5c400"), ("#0b0b0b", "#f7f4ea")]


def pts(poly):
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in poly)


def sticker(scr, cx, cy, text, rot, seed, big, t0):
    """Наклейка: каждая буква на своём обрывке бумаги, по краям скотч. cx, cy — левый край и центр, px."""
    R = random.Random(seed * 7919 + 1).random
    L = CH * 1.5 * big
    items, x = [], 0.0
    for ch in text:
        if ch == " ":
            x += L * .7
            continue
        fi = int(R() * len(ZFONTS))
        file, wght = ZFONTS[fi]
        size = L * (.78 + R() * .5) * (.62 if "Press" in file else 1)
        mw = max(size * .35, advance(file, wght, ch, size))
        pad = size * (.12 + R() * .14)
        r = R()
        style = "paper" if r < .42 else "dark" if r < .67 else "acc" if r < .82 else "bare"
        w, h = mw + pad * 2, size * 1.08 + pad * 1.2
        pc = ZPAL[int(R() * len(ZPAL))]
        j = size * .12
        poly = []
        for (x0, y0, x1, y1, n) in ((-w / 2, -h / 2, w / 2, -h / 2, 3), (w / 2, -h / 2, w / 2, h / 2, 2),
                                    (w / 2, h / 2, -w / 2, h / 2, 3), (-w / 2, h / 2, -w / 2, -h / 2, 2)):
            for i in range(n):
                t = i / n
                poly.append((x0 + (x1 - x0) * t + (R() - .5) * j, y0 + (y1 - y0) * t + (R() - .5) * j))
        dots = [(.12 + R() * .25, (R() - .5) * w * .85, (R() - .5) * h * .85, .6 + R() * 1.4, .6 + R() * 1.4) for _ in range(int(size * .7))]
        items.append(dict(ch=ch, fi=fi, size=size, w=w, h=h, style=style, pc=pc, poly=poly, dots=dots, line=R() - .5,
                          x=x + w / 2, y=(R() - .5) * L * .22, rot=(R() - .5) * .34, spin=1 if R() < .5 else -1))
        scr.zchars.setdefault(fi, set()).add(ch)
        x += w * (.86 + R() * .1)
    H = L * 1.6
    # не вылезать за правый край стекла (с запасом на скотч)
    cx = max(16 + L, min(cx, scr.w - 16 - L * 1.3 - x))
    out = []
    for it in items:
        bg, fg = it["pc"]
        g = []
        if it["style"] != "bare":
            g.append(f'<polygon points="{pts(it["poly"])}" transform="translate(2.2 3)" fill="#000" opacity=".75"/>')
            g.append(f'<polygon points="{pts(it["poly"])}" fill="{bg}"/>')
            dc = "#fff" if bg == "#0b0b0b" else "#000"
            g += [f'<rect x="{dx:.1f}" y="{dy:.1f}" width="{dw:.1f}" height="{dh:.1f}" fill="{dc}" opacity="{al:.2f}"/>' for al, dx, dy, dw, dh in it["dots"]]
            g.append(f'<rect x="{-it["w"] / 2:.1f}" y="{it["h"] * it["line"]:.1f}" width="{it["w"]:.1f}" height=".8" fill="{dc}" opacity=".18"/>')
            fill, stroke = fg, ""
        else:
            fill = "#ff6a10" if bg == "#0b0b0b" else bg
            stroke = f' stroke="#000" stroke-width="{it["size"] * .12:.1f}" paint-order="stroke" stroke-linejoin="round"'
        g.append(f'<text font-family="Z{it["fi"]}" font-size="{it["size"]:.1f}" text-anchor="middle" dominant-baseline="central" '
                 f'y="{it["size"] * .04:.1f}" fill="{fill}"{stroke}>{html.escape(it["ch"])}</text>')
        out.append(f'<g transform="translate({it["x"]:.1f} {it["y"]:.1f}) rotate({it["rot"] * 57.2958:.1f})">{"".join(g)}</g>')
    # скотч на крайних буквах
    if items:
        ends = [(items[0]["x"] - items[0]["w"] * .62, -H * .16, -1), (items[-1]["x"] + items[-1]["w"] * .62, -H * .12, 1)]
        for tx, ty, side in ends:
            tw, th, a = L * (1.05 + R() * .3), L * (.36 + R() * .08), side * (.62 + R() * .35)
            poly = [(-tw / 2, -th / 2), (tw / 2, -th / 2)]
            poly += [(tw / 2 + R() * th * .12, -th / 2 + th * q / 6) for q in range(7)]
            poly += [(-tw / 2, th / 2)]
            poly += [(-tw / 2 - R() * th * .12, th / 2 - th * q / 6) for q in range(7)]
            p = pts(poly)
            out.append(f'<g transform="translate({tx:.1f} {ty:.1f}) rotate({a * 57.2958:.1f})">'
                       f'<polygon points="{p}" transform="translate(1.5 2)" fill="#000" opacity=".22"/>'
                       f'<polygon points="{p}" fill="#e4dcc4" opacity=".42" stroke="#fff" stroke-opacity=".6" stroke-width=".8"/>'
                       f'<rect x="{-tw / 2:.1f}" y="{-th / 2:.1f}" width="{tw:.1f}" height="{th * .22:.1f}" fill="#fff" opacity=".22"/></g>')

    # --- как на сайте: подлёт целиком, затем прижатие слева направо;
    #     неприжатая часть загнута к зрителю (крупнее и темнее), потом глитч с RGB-разъездом
    uid = f"{seed}x{len(scr.zdefs)}"
    scr.zdefs.append(f'<g id="zk{uid}">{"".join(out)}</g>')
    xa, xb = -L * 1.7, x + L * 1.7
    W, cxp, fz = xb - xa, (xa + xb) / 2, (xb - xa) * .85
    io = lambda q: 2 * q * q if q < .5 else 1 - (-2 * q + 2) ** 2 / 2
    N, A, PZ = 16, Z_APPROACH, Z_PRESS
    D, sw = A + PZ, W / N
    strips = []
    for i in range(N):
        x0 = xa + i * sw
        scr.zdefs.append(f'<clipPath id="zc{uid}_{i}"><rect x="{x0 - .7:.1f}" y="{-L * 2.5:.1f}" width="{sw + 1.4:.1f}" height="{L * 5:.1f}"/></clipPath>')
        fr = []
        for k in range(13):
            tau = D * k / 12
            p1, p2 = min(1, tau / A), max(0, min(1, (tau - A) / PZ))
            hover = W * .5 * (1 - p1) ** 2
            hinge = W * io(p2)
            ang = (1.45 - .35 * io(p1)) * (1 - .2 * p2)
            kap = ang / max(1, W - hinge)
            xr = i * sw + sw / 2
            a = min(1.45, kap * (xr - hinge)) if xr > hinge else 0
            z = (xr - hinge) * math.sin(a) * .8 if a else 0
            if p2 >= 1:
                a = z = hover = 0
            sc = fz / max(fz * .35, fz - z - hover)
            dark = min(.55, math.sin(a) * .6)
            fr.append(f"{k * 100 / 12:.1f}%{{transform:translate({cxp * (1 - sc):.1f}px,0) scale({sc:.3f});"
                      f"filter:brightness({1 - dark:.2f});opacity:{min(1, p1 * 2.5):.2f}}}")
        scr.zcss.append(f"@keyframes z{uid}_{i}{{{''.join(fr)}}}")
        strips.append(f'<g class="zs" style="animation:z{uid}_{i} {D:.2f}s linear {t0:.2f}s both">'
                      f'<g clip-path="url(#zc{uid}_{i})"><use href="#zk{uid}"/></g></g>')
    use = lambda cls, flt, d: f'<use href="#zk{uid}" class="{cls}" filter="url(#{flt})" style="animation-delay:{d:.2f}s"/>'
    body = (use("zsh", "zfs", t0) + f'<g class="zg" style="animation-delay:{t0 + A + PZ * .4:.2f}s">' + "".join(strips)
            + use("zR", "zfr", t0 + A) + use("zC", "zfc", t0 + A) + "</g>")
    return f'<g transform="translate({cx:.1f} {cy:.1f}) rotate({rot * 57.2958:.2f})">{body}</g>'


# ---------------------------------------------------------------- разметка текста
MK = dict(h="hot", a="acc", d="dim", f="fg", k="ink", K="inkd", z="hz")


def mk(s, base="fg"):
    out, last = [], 0
    for m in re.finditer(r"\{([hadfkK]):([^{}]*)\}", s):
        if m.start() > last:
            out.append((s[last:m.start()], base))
        out.append((m.group(2), MK[m.group(1)]))
        last = m.end()
    if last < len(s):
        out.append((s[last:], base))
    return out


def plain(s):
    return "".join(t for t, _ in mk(s))


def wrap(s, w, base="fg", hang=0):
    cells = [(c, cl) for t, cl in mk(s, base) for c in t]
    words, cur = [], []
    for c in cells:
        if c[0] == " ":
            if cur:
                words.append(cur)
                cur = []
        else:
            cur.append(c)
    if cur:
        words.append(cur)
    lines, line = [], []
    for wd in words:
        if line and len(line) + 1 + len(wd) > w:
            lines.append(line)
            line = [(" ", base)] * hang
        if line and len(line) > hang:
            line.append((" ", line[-1][1]))
        line += wd
    lines.append(line)
    return lines


def group(cells):
    segs = []
    for c, cl in cells:
        if segs and segs[-1][1] == cl:
            segs[-1][0] += c
        else:
            segs.append([c, cl])
    return segs


# ---------------------------------------------------------------- холст
CSS = """
.t{font:%(fs)spx 'LZ',monospace;white-space:pre}
.fg{fill:%(fg)s}.dim{fill:%(dim)s}.hot{fill:%(hot)s}.acc{fill:%(acc)s}.ink{fill:%(ink)s}.inkd{fill:%(inkd)s}.hz{fill:%(hz)s}
.a{opacity:0;animation:on 1ms linear forwards}
.boot{animation:off 1ms linear forwards}
.cur{animation:blink 1.06s steps(1) infinite}
.trolley{animation:trolley 9s ease-in-out infinite alternate}
.pow{transform-box:view-box;transform-origin:50%% 50%%;animation:pow .5s ease-out both}
.ray{animation:ray 7s linear infinite}
.fl{animation:fl 5s steps(1) infinite}
.zsh{opacity:0;animation:zsh .55s ease-out both}
.zg{animation:zg .5s steps(1) both}
.zR,.zC{opacity:0;mix-blend-mode:screen;animation:zR .5s steps(1) forwards}.zC{animation-name:zC}
@keyframes on{to{opacity:1}}
@keyframes off{to{opacity:0}}
@keyframes blink{50%%{opacity:0}}
@keyframes trolley{from{transform:translateX(0)}to{transform:translateX(var(--tr))}}
@keyframes pow{0%%{transform:scale(1,.004);opacity:.2}55%%{transform:scale(1,.004);opacity:1}100%%{transform:scale(1,1)}}
@keyframes ray{from{transform:translateY(-160px)}to{transform:translateY(%(h)spx)}}
@keyframes fl{0%%,100%%{opacity:1}47%%{opacity:.93}49%%{opacity:1}83%%{opacity:.96}}
@keyframes zsh{0%%{transform:translate(18px,26px);opacity:0}25%%{opacity:.6}100%%{transform:none;opacity:0}}
@keyframes zg{0%%{transform:translate(3px,0);opacity:.8}12%%{transform:translate(-3px,1px);opacity:1}24%%{transform:translate(2px,-1px);opacity:.7}36%%{transform:translate(-1px,0);opacity:1}50%%{transform:translate(1px,0)}62%%,100%%{transform:none;opacity:1}}
@keyframes zR{0%%{opacity:.38;transform:translate(-5px,0)}15%%{opacity:0}30%%{opacity:.3;transform:translate(4px,1px)}45%%{opacity:0}60%%{opacity:.35;transform:translate(-2px,0)}75%%,100%%{opacity:0;transform:none}}
@keyframes zC{0%%{opacity:.38;transform:translate(5px,0)}15%%{opacity:0}30%%{opacity:.3;transform:translate(-4px,-1px)}45%%{opacity:0}60%%{opacity:.35;transform:translate(2px,0)}75%%,100%%{opacity:0;transform:none}}
@media (prefers-reduced-motion:reduce){.a{animation:none;opacity:1}.boot{display:none}.cur,.pow,.ray,.fl,.zg,.trolley{animation:none}.zs{animation:none!important}.zsh,.zR,.zC{display:none}.ray{display:none}}
"""


class Screen:
    """Фуллскрин-экран ЭЛТ с сеткой клеток; pad — поле от края стекла до сетки."""

    def __init__(self, cols, rows, pad=20):
        self.cols, self.rows = cols, rows
        self.w, self.h = round(cols * CW + 2 * pad), round(rows * CH + 2 * pad)
        self.ox = self.oy = pad
        self.chars, self.zchars, self.zdefs, self.zcss = set(), {}, [], []

    X = lambda s, c: s.ox + c * CW
    Y = lambda s, r: s.oy + r * CH

    def text(self, col, row, s, base="fg", center_w=None):
        segs = group([(c, cl) for t, cl in mk(s, base) for c in t]) if isinstance(s, str) else group(s)
        n = sum(len(t) for t, _ in segs)
        if center_w:
            col += max(0, (center_w - n) // 2)
        for t, _ in segs:
            self.chars.update(t)
        spans = "".join(f'<tspan class="{cl}">{html.escape(t)}</tspan>' for t, cl in segs)
        return f'<text class="t" xml:space="preserve" x="{self.X(col):.1f}" y="{self.Y(row) + BASE:.1f}">{spans}</text>'

    def rect(self, col, row, w, h, fill, extra=""):
        return f'<rect x="{self.X(col):.1f}" y="{self.Y(row):.1f}" width="{w * CW:.1f}" height="{h * CH:.1f}" fill="{fill}" {extra}/>'

    def window(self, x, y, w, h, title, body, active=False):
        """Окно текстового режима. body — список строк (str c разметкой или список клеток)."""
        g = [self.rect(x + 1, y + .5, w, h, "#000", 'opacity=".6"'), self.rect(x, y, w, h, P["ink"])]
        x0, y0 = self.X(x) + CW / 2, self.Y(y) + CH / 2
        x1, y1 = self.X(x + w - 1) + CW / 2, self.Y(y + h - 1) + CH / 2
        col = P["fg"] if active else P["dim"]
        for d in ((-2.5, 2.5) if active else (0,)):
            g.append(f'<rect x="{x0 - d:.1f}" y="{y0 - d:.1f}" width="{x1 - x0 + 2 * d:.1f}" height="{y1 - y0 + 2 * d:.1f}" fill="none" stroke="{col}" stroke-width="1.4"/>')
        t = f" {title} "
        lead = "{a:[■]}" if active else ""
        tw = len(t) + (3 if active else 0)
        g.append(self.rect(x + 2, y, tw, 1, P["ink"]))
        g.append(self.text(x + 2, y, lead + "{h:" + t + "}"))
        for i, line in enumerate(body):
            if line is not None:
                g.append(self.text(x + 2, y + 1 + i, line))
        return "\n".join(g)

    def bar(self, row, left, right=""):
        """Инверсная строка меню / статуса."""
        """Инверсная строка меню / статуса; по краям — сигнальные полосы."""
        z = 5
        band = self.rect(0, row, z, 1, "#0e0a04") + self.rect(self.cols - z, row, z, 1, "#0e0a04")
        hz = band + ('<g mask="url(#hzmask)">' + self.rect(0, row, z, 1, P["hz"])
                     + self.rect(self.cols - z, row, z, 1, P["hz"]) + '</g>')
        g = [self.rect(0, row, self.cols, 1, P["fg"]), self.text(z + 1, row, left, "inkd")]
        if right:
            g.append(self.text(self.cols - z - 1 - len(plain(right)), row, right, "inkd"))
        g.append(hz)
        return "\n".join(g)

    def logo(self, col, row, text, w, rows, center=True):
        grid = logo_bitmap(text, w, rows * 2)
        gh, gw = len(grid), len(grid[0])
        col += (w - gw) // 2 if center else 0
        out = []
        for y, line in enumerate(grid):
            c = mix(P["hot"], P["fg"], y / (gh * .6)) if y < gh * .6 else mix(P["fg"], P["acc"], (y - gh * .6) / (gh * .4))
            x = 0
            while x < gw:
                if line[x]:
                    s = x
                    while x < gw and line[x]:
                        x += 1
                    out.append(f'<rect x="{self.X(col + s):.1f}" y="{self.Y(row) + y * CH / 2:.1f}" width="{(x - s) * CW + .4:.1f}" height="{CH / 2 + .4:.1f}" fill="{c}"/>')
                x += 1
        return "\n".join(out)

    def meter(self, frac, cells, cls="fg"):
        """Шкала кранового индикатора нагрузки: сегменты ▮ между скобками, пиковая отметка | в конце шкалы."""
        f = round(frac * cells)
        out = [("[", "dim")]
        for i in range(cells):
            if i == cells - 1:
                out.append(("|", "acc"))
            out.append(("▮" if i < f else "░", cls if i < f else "dim"))
        return out + [("]", "dim")]

    def crane(self, x, y, w, h, t0=0):
        """Башенный кран, нарисованный тонкими линиями как на чертеже (px-координаты по клеткам).
        Стрела и противовесная консоль, кабина, решётчатая мачта с раскосами, основание;
        груз на тросе покачивается и медленно едет вдоль стрелы вместе с тележкой."""
        X, Y = self.X, self.Y
        ln = lambda x1, y1, x2, y2, col, sw=1.4: (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                                                   f'stroke="{col}" stroke-width="{sw}"/>')
        fg, hot, acc, dim = P["fg"], P["hot"], P["acc"], P["dim"]
        g = []
        jy = Y(y) + CH * .55            # уровень стрелы
        apex = (X(x + 4) + CW / 2, Y(y) - CH * .6)   # вершина оголовка
        ml, mr = X(x + 4) + 1.2, X(x + 5) - 1.2       # стойки мачты
        jl, jr = X(x) + 2, X(x + w) - 4              # концы консоли и стрелы
        # растяжки от оголовка
        g.append(ln(apex[0], apex[1], jl + CW * 1.2, jy, dim, 1))
        g.append(ln(apex[0], apex[1], X(x + w - 3), jy, dim, 1))
        g.append(ln(*apex, apex[0], jy, hot, 1.6))
        # стрела (двойная линия фермы) и противовес
        g.append(ln(jl, jy, jr, jy, acc, 1.8))
        g.append(ln(jl, jy + 4, X(x + 4), jy + 4, dim, 1))
        g.append(ln(X(x + 5), jy + 4, jr, jy + 4, dim, 1))
        for k in range(int((jr - jl) // CW)):
            xx = jl + k * CW
            if ml - 2 < xx < mr + 2:
                continue
            g.append(ln(xx, jy, xx + CW * .5, jy + 4, dim, .8))
            g.append(ln(xx + CW * .5, jy + 4, xx + CW, jy, dim, .8))
        g.append(f'<rect x="{jl:.1f}" y="{jy - 9:.1f}" width="{CW * 1.1:.1f}" height="9" fill="{acc}"/>')
        # мачта: две стойки + раскосы
        base = Y(y + h - 1) + CH * .5
        g.append(ln(ml, jy, ml, base, hot, 1.6))
        g.append(ln(mr, jy, mr, base, hot, 1.6))
        n = int((base - jy) // (CH * .75))
        for k in range(n):
            y1 = jy + k * (base - jy) / n
            y2 = jy + (k + 1) * (base - jy) / n
            g.append(ln(ml, y1, mr, y2, fg, .9) if k % 2 == 0 else ln(mr, y1, ml, y2, fg, .9))
        # кабина под стрелой справа от мачты
        g.append(f'<rect x="{mr + 1:.1f}" y="{jy + 5:.1f}" width="{CW * 1.3:.1f}" height="{CH * .75:.1f}" fill="none" stroke="{hot}" stroke-width="1.3"/>')
        g.append(f'<rect x="{mr + 4:.1f}" y="{jy + 8:.1f}" width="{CW * .6:.1f}" height="{CH * .3:.1f}" fill="{acc}"/>')
        # основание
        g.append(ln(ml - CW * 1.2, base, mr + CW * 1.2, base, hot, 2))
        g.append(ln(ml - CW * 1.2, base, ml - CW * 1.2, base + 6, hot, 1.6))
        g.append(ln(mr + CW * 1.2, base, mr + CW * 1.2, base + 6, hot, 1.6))
        # тележка + трос + груз (анимация)
        tx = X(x + w - 3) + CW / 2
        travel = -(CW * 3.2)
        trol = (f'<rect x="{tx - CW * .6:.1f}" y="{jy + 4:.1f}" width="{CW * 1.2:.1f}" height="4" fill="{acc}"/>'
                + ln(tx, jy + 8, tx, jy + CH * 2.2, fg, 1)
                + f'<rect x="{tx - CW * .9:.1f}" y="{jy + CH * 2.2:.1f}" width="{CW * 1.8:.1f}" height="{CH * .9:.1f}" fill="none" stroke="{hot}" stroke-width="1.4"/>'
                + ln(tx - CW * .9, jy + CH * 2.65, tx + CW * .9, jy + CH * 2.65, acc, 1.4))
        g.append(f'<g class="trolley" style="--tr:{travel:.1f}px">{trol}</g>')
        return "\n".join(g)

    def hazard(self, col, row, w, h=1):
        return self.rect(col, row, w, h, "url(#hzbar)")

    def stickers(self, key, t0):
        return "".join(sticker(self, self.X(c), self.Y(r), txt, rot, seed, big, t0 + i * .9)
                       for i, (c, r, txt, rot, seed, big) in enumerate(ZINE.get(key, [])))

    def render(self, content, path, zine="", r=12):
        w, h = self.w, self.h
        style = CSS % dict(fs=FS, h=h, **P) + "".join(self.zcss)
        style += font_face("PTMono.ttf", "LZ", "".join(self.chars))
        for fi, chs in self.zchars.items():
            style += font_face(ZFONTS[fi][0], f"Z{fi}", "".join(chs), ZFONTS[fi][1])
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
<style>{style}</style>
<defs>
<clipPath id="scr"><rect width="{w}" height="{h}" rx="{r}"/></clipPath>
<pattern id="scan" width="4" height="3" patternUnits="userSpaceOnUse"><rect y="2" width="4" height="1" fill="#000" opacity=".38"/></pattern>
<pattern id="desk" width="{CW * 2}" height="{CH}" patternUnits="userSpaceOnUse"><path d="M{CW * 2} 0H0V{CH}" fill="none" stroke="{P['grid']}" stroke-width=".8" opacity=".42"/></pattern>
<pattern id="hazard" width="16" height="16" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="16" height="16" fill="#120d04"/><rect width="8" height="16" fill="{P['hz']}"/></pattern>
<mask id="hzmask" maskUnits="userSpaceOnUse" x="0" y="0" width="100%" height="100%"><rect width="100%" height="100%" fill="url(#hazard)"/></mask>
<radialGradient id="vig" cx="50%" cy="50%" r="72%"><stop offset="60%" stop-color="#000" stop-opacity="0"/><stop offset="100%" stop-color="#000" stop-opacity=".72"/></radialGradient>
<radialGradient id="tube" cx="50%" cy="45%" r="70%"><stop offset="0" stop-color="{P['tube']}"/><stop offset="100%" stop-color="{P['ink']}"/></radialGradient>
<linearGradient id="rayg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{P['fg']}" stop-opacity="0"/><stop offset=".5" stop-color="{P['fg']}" stop-opacity=".05"/><stop offset="1" stop-color="{P['fg']}" stop-opacity="0"/></linearGradient>
<linearGradient id="glass" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".06"/><stop offset=".35" stop-color="#fff" stop-opacity="0"/></linearGradient>
<filter id="zfs" x="-20%" y="-50%" width="140%" height="200%"><feColorMatrix values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0"/><feGaussianBlur stdDeviation="5"/></filter>
<filter id="zfr"><feColorMatrix values="0 0 0 0 1  0 0 0 0 .08  0 0 0 0 .15  0 0 0 1 0"/></filter>
<filter id="zfc"><feColorMatrix values="0 0 0 0 1  0 0 0 0 .8  0 0 0 0 0  0 0 0 1 0"/></filter>
{''.join(self.zdefs)}
<filter id="glow" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="2.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
</defs>
<g clip-path="url(#scr)">
<rect width="{w}" height="{h}" fill="url(#tube)"/>
<g class="fl"><g filter="url(#glow)">
{content}
</g></g>
{zine}
<rect class="ray" width="{w}" height="160" fill="url(#rayg)"/>
<rect width="{w}" height="{h}" fill="url(#scan)"/>
<rect width="{w}" height="{h}" fill="url(#vig)"/>
<rect width="{w}" height="{h}" fill="url(#glass)"/>
</g>
</svg>"""
        path.write_text(svg)
        print(f"{path.relative_to(ROOT)}  {len(svg) // 1024} КБ")


def anim(el, t, cls="a"):
    return f'<g class="{cls}" style="animation-delay:{t:.2f}s">{el}</g>'


# ---------------------------------------------------------------- шапка
def build_header(D):
    COLS, ROWS = 100, 28
    s = Screen(COLS, ROWS)
    c = []

    # загрузка
    boot, t = [], 0.55
    lines = [
        ("{h:S-06 SITE TERMINAL}{d:   BLUEPRINT CONSOLE v1.0}", None),
        ("{d:(c) ituk06 · site no. 06}", None),
        ("", None),
        ("GROUND SURVEY ....... ", "soil stable {h:OK}"),
        ("FOUNDATION .......... ", "poured {h:OK}"),
        ("TOWER CRANE ......... ", "online {h:OK}"),
        ("HARD HAT CHECK ...... ", "{a:REQUIRED} {h:OK}"),
        ("", None),
    ]
    for i, (a, b) in enumerate(lines):
        boot.append(anim(s.text(1, 2 + i, a), t))
        if b:
            boot.append(anim(s.text(1 + len(plain(a)), 2 + i, b), t + .22))
            t += .22
        t += .2
    row = 2 + len(lines)
    pre = "ERECTING profile.bld  "
    boot.append(anim(s.text(1, row, pre + "{d:[}" + " " * 18 + "{d:]}"), t))
    for k in range(18):
        t += .045
        boot.append(anim(s.text(1 + len(pre) + 1 + k, row, "█"), t))
    t += .15
    boot.append(anim(s.text(1 + len(pre) + 20, row, "{h: 100%}"), t))
    t += .35
    boot.append(anim(s.text(1, row + 2, "{d:SITE\\>} build profile"), t))
    t += .45
    c.append(f'<g class="boot" style="animation-delay:{t:.2f}s">{"".join(boot)}</g>')

    # рабочий стол
    T = t
    c.append(anim(s.rect(0, 1, COLS, ROWS - 2, "url(#desk)"), T))
    c.append(s.bar(0, "{k:≡ S-06}   {k:S}ite  {k:P}lans  {k:C}rane  {k:T}ools  {k:H}elp", "{k:ituk06}@github  P3"))
    c.append(anim(s.bar(ROWS - 1, "{k:F1} Help  {k:F2} Projects  {k:F3} Stats  {k:F9} Crane  {k:F10} Exit",
                        "S-06 · P3 amber · under construction"), T))

    u = D["user"]
    langs = D["langs"]
    top = max(n for _, n in langs) if langs else 1
    status = "{h:backend intern}"
    wins = [
        (2, 2, 60, 14, "ITUK06 · SITE 06", True, []),
        (64, 2, 34, 14, "USER", False, [
            "{d:handle}   ituk06",
            "{d:name}     {h:Artur (Ituk)}",
            "{d:status}   " + status,
            "{d:study}    RTU MIREA",
            "{d:city}     Moscow",
            f"{{d:repos}}    {u['public_repos']} · {{a:*}} {D['stars']} stars",
            f"{{d:followers}} {u['followers']}",
            "{d:SITE GAUGES}",
            [("code     ", "dim")] + s.meter(D["code_share"], 9) + [(f" {round(D['code_share'] * 100):>3} %", "fg")],
            [("streak   ", "dim")] + s.meter(D["best"] / 7, 9, "acc") + [(f" {D['best']:>3} d", "acc")],
            [("activity ", "dim")] + s.meter(D["active_share"], 9, "hot") + [(f" {D['active_days']:>3} d", "hot")],
        ]),
        (2, 17, 60, 9, "NOW WORKING ON", False, [
            "{a:▪} {h:CrewUp}: Android app for local events, Kotlin + Compose",
            "{a:▪} {h:Avrora Input}: typing text char by char on macOS, Swift",
            "{a:▪} {h:Ramus for macOS}: ready-made DMG, IDEF0 / DFD modelling",
            "{a:▪} {h:PrivezKo-Bot}: delivery-service bot for Telegram",
            None,
            None,
            "{d:artur@site06:~$} lay brick",
        ]),
        (64, 17, 34, 9, "LANGUAGES · BY REPO", False,
         [[(f"{n:<8}", "dim")] + s.meter(k / top, 7) + [(f" {k}", "hot")] for n, k in langs]
         + [None, "{d:own repos · forks excluded}"]),
    ]
    for i, (x, y, w, h, title, active, body) in enumerate(wins):
        el = s.window(x, y, w, h, title, body, active)
        if active:
            el += s.logo(x + 2, y + 2, LOGO, 40, 7)
            el += s.crane(x + 43, y + 2, 14, 9)
            el += s.text(x + 2, y + 10, "{h:building software, one brick at a time}", center_w=40)
            el += s.text(x + 2, y + 12, "{d:Python · Go · C++ · Git · PostgreSQL · FastAPI · NodeJS}", center_w=40)
        c.append(anim(el, T + .12 + i * .14))
    cx = 2 + 2 + len("artur@site06:~$ lay brick") + 1
    c.append(anim(f'<g class="cur">{s.rect(cx, 24, .9, 1, P["fg"])}</g>', T + .7))

    content = f'<g class="pow">{"".join(c)}</g>'
    s.render(content, OUT / "header.svg", s.stickers("header", T + 1.0), r=14)


# ---------------------------------------------------------------- карточки проектов
def build_cards(D):
    COLS, ROWS = 48, 7
    for old in OUT.glob("card-*.svg"):
        old.unlink()
    cards = []
    for full in D["pins"]:
        desc = DESC.get(full) or html.escape((D["by_name"].get(full) or {}).get("description") or "")
        if "/" not in full:  # карточка целой организации
            rs = D["by_org"].get(full, [])
            lg = " · ".join(l for l, _ in Counter(x["language"] for x in rs if x["language"]).most_common(2))
            owner, name = full, full
            r = dict(org=True, n=len(rs), langs=lg, stars=sum(x["stargazers_count"] for x in rs))
        else:
            r = D["by_name"].get(full, {})
            owner, name = full.split("/")
        s = Screen(COLS, ROWS, pad=14)
        body = wrap(desc, COLS - 4)[:3]
        while len(body) < 3:
            body.append(None)
        lang = r.get("language") or "—"
        meta = f"{{a:*}} {r.get('stargazers_count', 0)}   {{d:lang}} {lang}"
        if r.get("org"):
            meta = f"{{d:org}} {r['n']} repos   {{d:langs}} {r['langs']}"
        if r.get("fork"):
            meta += "   {d:fork}"
        body += [None, meta]
        title = name.upper() if owner in (USER, name) else f"{owner}/{name}".upper()
        if r.get("org"):
            title = f"@{name}".upper()
        el = s.window(0, 0, COLS, ROWS, title, body, active=True)
        btn = "[ ORG ]" if r.get("org") else "[ OPEN ]"
        el += s.text(COLS - 2 - len(btn), ROWS - 2, "{h:" + btn + "}")
        key = f"card-{name}"
        s.render(el, OUT / f"{key}.svg", s.stickers(key, .25), r=10)
        cards.append((full, f"{key}.svg"))
    return cards


def build_readme(cards):
    link = lambda f: f"https://github.com/{f}"
    img = lambda f, svg: f'<a href="{link(f)}"><img src="assets/{svg}" width="49%" alt="{f}"></a>'
    rows = "\n".join("  " + " ".join(img(*c) for c in cards[i:i + 2]) for i in range(0, len(cards), 2))
    (ROOT / "README.md").write_text(f"""<p align="center">
  <img src="assets/header.svg" width="100%" alt="S-06 site terminal · under construction · ituk06">
</p>

<p align="center">
  <img src="assets/resume.svg" width="100%" alt="crew file · Artur Yasaviev · resume">
</p>

<p align="center">
{rows}
</p>

<p align="center">
  <img src="assets/stats.svg" width="100%" alt="activity over the last year and counters">
</p>

<sub>screens are rendered daily from pinned repos by <a href="gen/build.py">gen/build.py</a> · fonts: PT Mono, Rubik Mono One and a zine set (OFL)</sub>
""")


# ---------------------------------------------------------------- статистика
def build_stats(D):
    COLS, ROWS = 100, 15
    s = Screen(COLS, ROWS)
    c = []
    cal = D["cal"]
    c.append(s.window(0, 0, 65, 14, f"ACTIVITY · BY DAY · {len(cal)} DAYS", [], active=True))
    # один столбик = один день, высота = число contributions за этот день
    x0c, x1c = 5.6, 63.4
    top, base = 2.3, 9.6
    n_days = len(cal)
    px0, px1 = s.X(x0c), s.X(x1c)
    step = (px1 - px0) / n_days
    bw = max(1.0, step * .78)
    ybase, ytop = s.Y(base), s.Y(top)
    ph = ybase - ytop
    max_n = max([n for *_, n in cal] + [1])
    g = []
    s.chars.update("JanFebMarAprMayJunJulAugSepOctNovDec0123456789")
    # сетка и шкала по вертикали
    ticks = sorted({0, round(max_n / 2), max_n})
    for v in ticks:
        y = ybase - ph * v / max_n
        if v:
            g.append(f'<line x1="{px0:.1f}" y1="{y:.1f}" x2="{px1:.1f}" y2="{y:.1f}" stroke="{P["grid"]}" stroke-width=".6" opacity=".28" stroke-dasharray="2 4"/>')
            g.append(f'<text class="t dim" xml:space="preserve" text-anchor="end" x="{px0 - 5:.1f}" y="{y + 5:.1f}" style="font-size:12px">{v}</text>')
    g.append(f'<line x1="{px0:.1f}" y1="{ybase:.1f}" x2="{px1:.1f}" y2="{ybase:.1f}" stroke="{P["dim"]}" stroke-width="1"/>')
    # подписи месяцев
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    last_m = None
    for i, (d, lvl, n) in enumerate(cal):
        date = dt.date.fromisoformat(d)
        if date.month != last_m:
            last_m = date.month
            if i > 0:
                x = px0 + i * step
                g.append(f'<line x1="{x:.1f}" y1="{ytop - 4:.1f}" x2="{x:.1f}" y2="{ybase:.1f}" stroke="{P["grid"]}" stroke-width=".5" opacity=".22"/>')
            if i < n_days - 12:
                x = px0 + i * step + 3
                g.append(f'<text class="t dim" xml:space="preserve" x="{x:.1f}" y="{ybase + 16:.1f}" style="font-size:13px">{months[date.month - 1]}</text>')
    # столбики по дням
    for i, (d, lvl, n) in enumerate(cal):
        x = px0 + i * step + (step - bw) / 2
        if n == 0:
            g.append(f'<rect x="{x:.2f}" y="{ybase - 1.4:.1f}" width="{bw:.2f}" height="1.4" fill="{P["dim"]}" opacity=".35"/>')
            continue
        h = max(3.0, ph * n / max_n)
        col = P["hot"] if n >= max_n * .5 else P["fg"]
        delay = .15 + i / n_days * .9
        g.append(f'<rect class="a" style="animation-delay:{delay:.2f}s" x="{x:.2f}" y="{ybase - h:.2f}" width="{bw:.2f}" height="{h:.2f}" fill="{col}"/>')
    c.append("".join(g))
    c.append(s.text(x0c, 11.3, "{d:one bar = one day}"))
    c.append(s.text(63.4 - len(f"{D['total']} contributions this year"), 11.3, f"{{h:{D['total']}}} {{d:contributions this year}}"))

    u = D["user"]
    rows = [
        ("contributions", str(D["total"])),
        ("best streak", f"{D['best']} d"),
        ("current streak", f"{D['cur']} d"),
        None,
        ("repositories", str(u["public_repos"])),
        ("stars (own)", str(D["stars"])),
        ("followers", str(u["followers"])),
        ("on GitHub since", u["created_at"][:4]),
    ]
    kv = [None if r is None else f"{{d:{r[0]:<16}}}{{h:{r[1]}}}" for r in rows]
    c.append(anim(s.window(67, 0, 33, 14, "COUNTERS", kv), .3))
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    c.append(s.bar(ROWS - 1, f"{{k:F3}} Stats   updated {now}", "github actions · daily"))
    s.render("".join(c), OUT / "stats.svg", s.stickers("stats", 1.3))


# ---------------------------------------------------------------- резюме
def build_resume(D):
    COLS, ROWS = 100, 29
    s = Screen(COLS, ROWS)
    c = []
    c.append(s.bar(0, "{k:≡ S-06}   {k:P}ersonnel file  {k:C}rew  {k:S}kills", "{k:ituk06}@github  P4"))

    crew = [
        "{d:name}      {h:Artur Yasaviev}",
        "{d:roles}     {a:▸} {h:Python Backend Developer}",
        "           {a:▸} {h:ML Engineer / Data Scientist}",
        "           {a:▸} {h:Data Science intern}",
        None,
        "{d:work}      Python dev, commercial · {h:Mar 2025 → now}",
        "{d:study}     RTU MIREA · software engineering · {h:2028}",
        "{d:school}    Yandex School of Data Analysis · {h:now}",
        "{d:city}      Moscow",
        "{d:langs}     English {h:B2} · Chinese {h:HSK 1}",
        None,
        "{d:telegram}  {h:@behet1e}   {d:kaggle} {h:arturya}",
    ]
    skills = [
        "{a:▪} {h:Backend}  Python · FastAPI · gRPC",
        "           aiogram 3 · SQLAlchemy",
        "{a:▪} {h:Queues}   Celery · Redis",
        "{a:▪} {h:Data}     SQL · PostgreSQL · pandas",
        "{a:▪} {h:ML}       classification · clustering",
        "{a:▪} {h:LLM}      RAG · BM25 · RRF · Qdrant",
        "           embeddings · reranking",
        "{a:▪} {h:Infra}    Docker · Linux · Git · CI/CD",
        "{a:▪} {h:Tests}    pytest · Locust",
    ]
    xp = [
        "{h:PhotoGeneryAI}  {d:video generation backend}",
        "  ML API · Redis + Celery queue · pytest",
        "{h:PrivezKo}  {d:delivery service}",
        "  pricing by zone/weight/size · PostgreSQL",
        "  reports automated with pandas",
        "{h:Ozon card builder}  {d:infographics}",
        "  Ozon API + Photoshop API",
    ]
    wins = [
        "{h:Барсер}  {a:[1st place]} {d:Innoglobalhack, BARS Group}",
        "  support bot: topics, intents, RAG answers",
        "  with citations · Telegram + Jira · FastAPI",
        "{h:FastAPI Device Data Service}  {d:telemetry}",
        None,
        "{a:▪} {d:Young&&Yandex 2026} · finalist",
        "{a:▪} {d:Alfa Future} · AI in fintech, Feb 2026",
    ]
    wins_ = [
        (2, 2, 56, 15, "CREW FILE · ARTUR YASAVIEV", True, crew),
        (60, 2, 38, 15, "TOOLS ON SITE", False, skills),
    ]
    wins_ = wins_[:2] + [
        (2, 18, 48, 10, "EXPERIENCE · COMMERCIAL", False, xp),
        (52, 18, 46, 10, "PROJECTS & SITE WINS", False, wins),
    ]
    for i, (x, y, w, h, title, active, body) in enumerate(wins_):
        c.append(anim(s.window(x, y, w, h, title, body, active), .15 + i * .14))
    c.append(s.bar(ROWS - 1, "{k:F4} Crew file", "S-06 · P4 amber · under construction"))
    s.render("".join(c), OUT / "resume.svg", s.stickers("resume", 1.2))



if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    cache = os.environ.get("LZ_CACHE")  # локально: LZ_CACHE=/tmp/lz.json, чтобы не жечь лимит API
    if cache and os.path.exists(cache):
        D = json.load(open(cache))
    else:
        D = fetch()
        if cache:
            json.dump(D, open(cache, "w"))
    build_header(D)
    build_readme(build_cards(D))
    build_stats(D)
    build_resume(D)
