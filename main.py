#!/usr/bin/env python3
"""news-image-20261205 — draws the Saturday 5 December 2026 world-news
broadsheet (1024x1024 PNG) with a fresh pure-Python TTF rasterizer.

Stdlib only. Deterministic: no network, no wall clock, no randomness.
Writes out/entry.png next to this file (and $OUTPUT_DIR/entry.png when set).
"""

import math
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ttffont

W = H = 1024

# ---------------------------------------------------------------- colours
WHITE = (255, 255, 255)
NAVY = (22, 35, 63)        # masthead / footer band
NAVY2 = (27, 42, 74)       # OFFICIAL pill
GOLD = (201, 162, 39)
CREAM = (250, 243, 227)    # ticker strip
RED = (200, 32, 32)        # labels, badges, DATE CHECK
RED_DK = (178, 34, 34)
GREEN = (30, 130, 60)      # CONFIRMED pill
PURPLE = (107, 63, 160)    # TODAY pill
AMBER = (232, 180, 60)     # CLAIM pill
AMBER_TX = (60, 40, 10)
DARK = (32, 32, 32)        # body text
GREY = (110, 110, 110)     # source lines
LGREY = (224, 224, 224)    # card borders
MAP_SEA = (220, 230, 236)
MAP_LAND = (232, 220, 192)

# ------------------------------------------------------------------ fonts
_HERE = os.path.dirname(os.path.abspath(__file__))
REG = ttffont.Font(os.path.join(_HERE, "fonts", "LiberationSerif-Regular.ttf"))
BOLD = ttffont.Font(os.path.join(_HERE, "fonts", "LiberationSerif-Bold.ttf"))
ITAL = ttffont.Font(os.path.join(_HERE, "fonts", "LiberationSerif-Italic.ttf"))

WARNINGS = []


def warn(msg):
    WARNINGS.append(msg)


# ----------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.buf = bytearray(b"\xff" * (w * h * 3))

    def rect(self, x0, y0, x1, y1, rgb):
        x0 = max(0, int(x0))
        y0 = max(0, int(y0))
        x1 = min(self.w, int(x1))
        y1 = min(self.h, int(y1))
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(rgb) * (x1 - x0)
        for y in range(y0, y1):
            o = (y * self.w + x0) * 3
            self.buf[o:o + len(row)] = row

    def vgrad(self, x0, y0, x1, y1, stops):
        """Vertical gradient. stops = [(pos 0..1, rgb), ...] sorted."""
        x0 = max(0, int(x0))
        y0 = max(0, int(y0))
        x1 = min(self.w, int(x1))
        y1 = min(self.h, int(y1))
        if x1 <= x0 or y1 <= y0:
            return
        span = y1 - y0
        for y in range(y0, y1):
            t = (y - y0) / max(1, span - 1)
            c0, c1 = stops[0], stops[-1]
            for i in range(len(stops) - 1):
                if stops[i][0] <= t <= stops[i + 1][0]:
                    c0, c1 = stops[i], stops[i + 1]
                    break
            p0, p1 = c0[0], c1[0]
            f = 0.0 if p1 == p0 else (t - p0) / (p1 - p0)
            r = int(c0[1][0] + (c1[1][0] - c0[1][0]) * f)
            g = int(c0[1][1] + (c1[1][1] - c0[1][1]) * f)
            b = int(c0[1][2] + (c1[1][2] - c0[1][2]) * f)
            row = bytes((r, g, b)) * (x1 - x0)
            o = (y * self.w + x0) * 3
            self.buf[o:o + len(row)] = row

    def hgrad(self, x0, y0, x1, y1, stops):
        x0 = max(0, int(x0))
        y0 = max(0, int(y0))
        x1 = min(self.w, int(x1))
        y1 = min(self.h, int(y1))
        if x1 <= x0 or y1 <= y0:
            return
        span = x1 - x0
        rowbytes = bytearray()
        for x in range(x0, x1):
            t = (x - x0) / max(1, span - 1)
            c0, c1 = stops[0], stops[-1]
            for i in range(len(stops) - 1):
                if stops[i][0] <= t <= stops[i + 1][0]:
                    c0, c1 = stops[i], stops[i + 1]
                    break
            p0, p1 = c0[0], c1[0]
            f = 0.0 if p1 == p0 else (t - p0) / (p1 - p0)
            rowbytes += bytes((
                int(c0[1][0] + (c1[1][0] - c0[1][0]) * f),
                int(c0[1][1] + (c1[1][1] - c0[1][1]) * f),
                int(c0[1][2] + (c1[1][2] - c0[1][2]) * f)))
        for y in range(y0, y1):
            o = (y * self.w + x0) * 3
            self.buf[o:o + len(rowbytes)] = rowbytes

    def line(self, x0, y0, x1, y1, rgb, w=1):
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        hw = w // 2
        while True:
            self.rect(x0 - hw, y0 - hw, x0 + hw + 1, y0 + hw + 1, rgb)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

    def poly(self, pts, rgb):
        """Even-odd scanline fill of a polygon [(x, y), ...]."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h - 1, int(math.ceil(max(ys))))
        edges = []
        n = len(pts)
        for i in range(n):
            x0, y0e = pts[i]
            x1, y1e = pts[(i + 1) % n]
            if y0e != y1e:
                edges.append((x0, y0e, x1, y1e))
        for y in range(y0, y1 + 1):
            xs = []
            for (ex0, ey0, ex1, ey1) in edges:
                if (ey0 <= y < ey1) or (ey1 <= y < ey0):
                    xs.append(ex0 + (y - ey0) * (ex1 - ex0) / (ey1 - ey0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                xa = int(math.ceil(xs[i]))
                xb = int(xs[i + 1])
                if xb > xa:
                    self.rect(xa, y, xb, y + 1, rgb)

    def circle(self, cx, cy, r, rgb):
        cx, cy, r = int(cx), int(cy), int(r)
        for dy in range(-r, r + 1):
            dx = int(math.sqrt(max(0, r * r - dy * dy)))
            self.rect(cx - dx, cy + dy, cx + dx + 1, cy + dy + 1, rgb)

    def ellipse_cap(self, cx, cy, rx, ry, y0, y1, rgb):
        """Ellipse clipped vertically to [y0, y1]: the part outside the
        strip is flattened onto the strip edge, so the shape never
        spills into the card text below a scene."""
        pts = []
        for i in range(65):
            a = 2 * math.pi * i / 64
            px = cx + rx * math.cos(a)
            py = cy + ry * math.sin(a)
            py = max(y0, min(y1, py))
            pts.append((px, py))
        self.poly(pts, rgb)

    def ellipse(self, cx, cy, rx, ry, rgb):
        cx, cy, rx, ry = int(cx), int(cy), int(rx), int(ry)
        for dy in range(-ry, ry + 1):
            t = 1.0 - (dy * dy) / float(ry * ry)
            dx = int(rx * math.sqrt(max(0.0, t)))
            self.rect(cx - dx, cy + dy, cx + dx + 1, cy + dy + 1, rgb)

    def ellipse_outline(self, cx, cy, rx, ry, rgb, w=1):
        prev = None
        for i in range(65):
            a = 2 * math.pi * i / 64
            px = cx + rx * math.cos(a)
            py = cy + ry * math.sin(a)
            if prev is not None:
                self.line(prev[0], prev[1], px, py, rgb, w)
            prev = (px, py)

    def round_rect(self, x0, y0, x1, y1, r, rgb):
        x0, y0, x1, y1, r = int(x0), int(y0), int(x1), int(y1), int(r)
        self.rect(x0 + r, y0, x1 - r, y1, rgb)
        self.rect(x0, y0 + r, x1, y1 - r, rgb)
        self.circle(x0 + r, y0 + r, r, rgb)
        self.circle(x1 - r, y0 + r, r, rgb)
        self.circle(x0 + r, y1 - r, r, rgb)
        self.circle(x1 - r, y1 - r, r, rgb)

    def blit(self, x, y, w, h, xoff, yoff, alpha, rgb):
        r, g, b = rgb
        for yy in range(h):
            cy = y + yoff + yy
            if cy < 0 or cy >= self.h:
                continue
            rowbase = cy * self.w * 3
            arow = alpha[yy * w:(yy + 1) * w]
            for xx in range(w):
                a = arow[xx]
                if a == 0:
                    continue
                cx = x + xoff + xx
                if cx < 0 or cx >= self.w:
                    continue
                o = rowbase + cx * 3
                if a == 255:
                    self.buf[o] = r
                    self.buf[o + 1] = g
                    self.buf[o + 2] = b
                else:
                    self.buf[o] = (r * a + self.buf[o] * (255 - a)) // 255
                    self.buf[o + 1] = (g * a + self.buf[o + 1] * (255 - a)) // 255
                    self.buf[o + 2] = (b * a + self.buf[o + 2] * (255 - a)) // 255


# ------------------------------------------------------------------- text
def draw_text(cv, font, x, baseline, s, px, color, align="left"):
    """Draw text at baseline y. align: left (x = left edge), center
    (x = centre), right (x = right edge). Returns drawn width."""
    w = font.width(s, px)
    if align == "center":
        x = x - w / 2.0
    elif align == "right":
        x = x - w
    pen = x
    for ch in s:
        g = font.render_glyph(ord(ch), px)
        if g is not None:
            cv.blit(int(round(pen)), int(baseline), g[0], g[1], g[2], g[3], g[4], color)
        pen += font.advance(ord(ch), px)
    return w


def draw_rich(cv, segs, x, baseline):
    """Draw [(font, px, color, text), ...] sequentially. Returns width."""
    pen = x
    for (font, px, color, s) in segs:
        pen += draw_text(cv, font, pen, baseline, s, px, color)
    return pen - x


def wrap(font, s, px, max_w):
    words = s.split(" ")
    lines = []
    cur = ""
    for wd in words:
        trial = wd if not cur else cur + " " + wd
        if font.width(trial, px) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def fit_px(font, s, max_px, max_w, floor=6.5):
    """Largest size <= max_px (0.5 steps) whose width fits max_w."""
    px = float(max_px)
    while px > floor and font.width(s, px) > max_w:
        px -= 0.5
    return px


def draw_block(cv, font, x, first_baseline, lines, px, color, lh, max_lines=None, label=""):
    """Draw wrapped lines; warns (and truncates) if over max_lines."""
    if max_lines is not None and len(lines) > max_lines:
        warn("%s: %d lines, max %d — truncated: %r" % (label, len(lines), max_lines, lines[max_lines:]))
        lines = lines[:max_lines]
    for i, ln in enumerate(lines):
        draw_text(cv, font, x, first_baseline + i * lh, ln, px, color)
    return lines


def pill(cv, x_right, y, text, px, font, fill, fg, h=16, pad=7):
    """Rounded status pill, right edge at x_right, top at y. Returns width."""
    w = font.width(text, px) + pad * 2
    x0 = x_right - w
    cv.round_rect(x0, y, x_right, y + h, 8, fill)
    draw_text(cv, font, x0 + pad, y + h - 4, text, px, fg)
    return w


def badge(cv, cx, cy, n, r=11):
    cv.circle(cx, cy, r, RED)
    px = 13 if r >= 11 else 10
    draw_text(cv, BOLD, cx, cy + px * 0.36, str(n), px, WHITE, align="center")


def label_pill(cv, x_right, y, text, px=9):
    """Red scene-label pill straddling the scene's bottom edge."""
    w = BOLD.width(text, px) + 12
    x0 = x_right - w
    cv.round_rect(x0, y, x_right, y + 16, 8, RED)
    draw_text(cv, BOLD, x0 + 6, y + 12, text, px, WHITE)
    return w


# ------------------------------------------------------------------ data
STATS = [
    ("F-16 DOWN", "1", "pilot saved"),
    ("GAMBIA VOTERS", "1.15M", "7 on ballot"),
    ("FUJIAN TUNNEL DEAD", "26", "truck fire"),
    ("DOHA FORUM", "6,750", "delegates · 126 nations"),
    ("BITCOIN", "<$45K", "lowest in 2 yrs"),
    ("LAST US MILITARY EXECUTION", "65 yrs", "since 1961"),
]

TICKER = ("F-16 down off Iran · Gambia votes · Riyadh missile shot down · "
          "Bitcoin under $45k · Doha Forum opens — all dated 5 Dec")

UTC_LINE = ("THE DAY IN UTC — OVERNIGHT F-16 rescue confirmed · 08:00 "
            "Gambia polls open · 12:00 UTC Bitcoin $44,616 · 12:30 GMT "
            "Chelsea v Liverpool · 13:00 CT Fort Hood execution · 17:00 "
            "Gambia polls close · 18:00 CET Meloni at Atreju")

# pill: (text, fill, fg)
CLAIM = ("CLAIM", AMBER, AMBER_TX)
CONFIRMED = ("CONFIRMED", GREEN, WHITE)
OFFICIAL = ("OFFICIAL", NAVY2, WHITE)
TODAY = ("TODAY", PURPLE, WHITE)

HEROES = [
    dict(n=1, scene="f16", cat="STRAIT OF HORMUZ · US-IRAN WAR",
         head="F-16 Down Off Iran; Pilot Rescued by Drone Boat",
         body=("A US F-16 went down near the Strait of Hormuz on Friday; a "
               "drone boat picked up the pilot. Iran claims friendly fire — "
               "the cause is unclear."),
         why="A second US jet lost in the Iran war raises the stakes at Doha.",
         src="WSJ · CNN · REUTERS", pill=CLAIM, label=None),
    dict(n=2, scene="gambia", cat="THE GAMBIA · ELECTION",
         head="Gambia Votes as Barrow Seeks a Third Term",
         body=("Over 1.15 million voters choose among seven candidates, led "
               "by President Adama Barrow. Polls open 08:00–17:00 GMT; the "
               "winner takes all in one round."),
         why=("Only the second vote since Yahya Jammeh's 2017 ouster, "
              "testing West African term-limit norms."),
         src="IEC · FRANCE 24 · AP", pill=TODAY, label="1.15M VOTERS"),
    dict(n=3, scene="ukraine", cat="UKRAINE · ENERGY & WAR",
         head="Ukraine Enforces All-Day Power Cuts After Grid Strikes",
         body=("Ukrenergo runs round-the-clock hourly outages today; in "
               "Kherson 40,500 are without heat. Rosatom floats a 5 Dec "
               "truce to fix Zaporizhzhia's 330 kV line after its 28th "
               "blackout."),
         why=("Winter grid strain deepens as nuclear cooling safety relies "
              "on emergency diesels."),
         src="UKRENERGO · IAEA · ISW", pill=OFFICIAL, label="ALL-DAY CUTS"),
]

GRID = [
    dict(n=4, scene="forthood", cat="UNITED STATES · JUSTICE",
         head="First Military Execution Set at Fort Hood",
         body=("Ex-Maj. Nidal Hasan faces a firing squad at 1 p.m. CST for "
               "the 2009 shooting that killed 13."),
         src="SCOTUS · GUARDIAN · AP", pill=TODAY, label="FIRST IN 65 YRS", insc=None),
    dict(n=5, scene="delhi", cat="INDIA · DIPLOMACY",
         head="Putin and Modi Sign Deals in Delhi",
         body=("India and Russia signed a dozen-plus pacts at the 23rd "
               "summit, setting a $100bn trade target by 2030."),
         src="REUTERS · TOI", pill=CONFIRMED, label=None, insc=None),
    dict(n=6, scene="riyadh", cat="SAUDI ARABIA · MISSILE DEFENCE",
         head="Saudis Down Houthi Missile Aimed at Riyadh",
         body=("The Saudi-led coalition said early Saturday it shot down a "
               "Houthi missile aimed at Riyadh."),
         src="REUTERS · AP", pill=CONFIRMED, label=None, insc=None),
    dict(n=7, scene="doha", cat="QATAR · DIPLOMACY",
         head="24th Doha Forum Opens on 'Global Trust'",
         body=("6,750 delegates from 126 nations gather for two days on "
               "'Redefining Global Trust'."),
         src="QNA · EURONEWS", pill=TODAY, label="24TH DOHA", insc=None),
    dict(n=8, scene="spicejet", cat="INDIA · AVIATION",
         head="SpiceJet Halts Scheduled Flights for Six Days",
         body=("Cash-strapped carrier suspends commercial schedules 5–10 "
               "Dec amid soaring fuel costs."),
         src="THE HINDU · INDIA TODAY", pill=TODAY, label="6-DAY HALT", insc=None),
    dict(n=9, scene="fujian", cat="CHINA · DISASTER",
         head="Fujian Tunnel Truck Fire Kills 26",
         body=("A truck fire in a Fujian tunnel killed 26 people, the day's "
               "deadliest single accident."),
         src="AL JAZEERA · HORIZON", pill=CONFIRMED, label=None, insc="26"),
    dict(n=10, scene="bitcoin", cat="MARKETS · CRYPTO",
         head="Bitcoin Slides Below $45,000",
         body=("The coin fell under $45,000 — $44,476 at last check, its "
               "lowest in two years."),
         src="COINGECKO", pill=CONFIRMED, label=None, insc="<$45K"),
    dict(n=11, scene="sydney", cat="AUSTRALIA · WEATHER",
         head="Total Fire Bans Grip Sydney in 40°C Heat",
         body=("Dry north-westerlies and El Niño heat keep Greater Sydney "
               "and NSW under extreme fire alerts."),
         src="BOM · RFS · GUARDIAN", pill=OFFICIAL, label="FIRE BAN", insc="40°C"),
    dict(n=12, scene="nvidia", cat="UNITED STATES · TECH",
         head="Nvidia Delays Filing as Board Probes Huang",
         body=("Late 10-Q notice cites 'material weaknesses' as the board "
               "investigates the CEO over export controls."),
         src="WSJ · SEC FILING", pill=OFFICIAL, label=None, insc=None),
    dict(n=13, scene="chess", cat="SWITZERLAND · CHESS",
         head="Chess Takes a Rest Day in Geneva",
         body=("Sindarov leads Gukesh 5½–3½ after Friday's 41-move Game 9 "
               "draw. Game 10 is Sunday."),
         src="FIDE · REUTERS", pill=TODAY, label=None, insc="5½–3½"),
]

# also-on: (number, topic, headline, outlet)
ALSO = [
    (14, "BOLIVIA", "Diesel-subsidy strike, day six", "INFOBAE"),
    (15, "VENEZUELA", "González & Machado rally at Coromoto", "EL PAÍS"),
    (16, "ITALY", "Meloni keynote at Atreju rally, 18:00 CET", "ATREJU"),
    (17, "EUROPE · FOOTBALL", "16 UEFA sides play 2027 WWC deciders", "UEFA"),
    (18, "S. AFRICA", "Gales, hail batter KwaZulu-Natal coast", "SAWS"),
    (19, "RUSSIA · WAR", "Kyiv hits Stavropol plant, overnight fire", "CLAIM"),
    (20, "UKRAINE", "Kyiv holds Pokrovsk line, routes open", "UKRAINE MILITARY"),
    (21, "WORLD · CHILDREN", "7 Ukrainian children return home", "WHITE HOUSE"),
    (22, "US · ENERGY", "US eases Lukoil station rules abroad", "US TREASURY"),
    (23, "UAE", "Greece's PM hosted in Abu Dhabi", "REUTERS"),
    (24, "US · SPACE", "Falcon 9 launches NROL-132 from Vandenberg", "SPACEX"),
    (25, "UAE · F1", "Abu Dhabi qualifying sets grid; Antonelli champ", "F1"),
    (26, "UK · EPL", "Chelsea host Liverpool, 12:30 GMT", "EPL"),
    (27, "FAITH", "First full day of Hanukkah; candles at dusk", "CALENDAR"),
    (28, "WORLD", "World Soil Day and International Volunteer Day", "UN"),
    (29, "TUNISIA", "23 migrants dead off coast, incl. 4 children", "HORIZON"),
    (30, "JAPAN", "Jets scrambled after Russian helicopter", "HORIZON"),
]

DATE_CHECK = [
    "US jobs -6,000 (4 Dec)", "Bolton 6-mo sentence (4 Dec)",
    "Kim home from China (4 Dec)", "RBI repo 6.00% (4 Dec)",
    "Papua toll 62 (4 Dec)", "Kyiv hit Fri eve, 2 killed (4 Dec)",
    "Sarov blast, 5 dead (4 Dec)", "Lebanon grenade (3–4 Dec)",
    "Mauritania boat toll (1–3 Dec)", "China space-weapon test (1 Dec)",
    "Horn of Africa $2.8bn appeal (2 Dec)", "Cuba leaflet plane (4 Dec)",
    "Kuno cheetah cubs (4 Dec)", "Chess Game 9 draw (4 Dec)",
    "Türkiye quake (3 Dec)", "El Niño record (3 Dec)",
    "Billie Holiday pardon (4 Dec)", "Vance-Gulf talks (4 Dec)",
]

FOOTER = ("CONFIRMED 2+ outlets · OFFICIAL court/agency/data · CLAIM 1 side, "
          "unverified · TODAY set for 5 Dec · All 30 items dated 5 Dec 2026 "
          "(any time zone) · Original editorial vector art, not photos")


# ----------------------------------------------------------------- scenes
def _stars(cv, x, y, w, h, pts):
    for (fx, fy) in pts:
        cv.circle(x + fx * w, y + fy * h, 1, WHITE)


def scene_f16(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + int(h * 0.62),
             [(0.0, (52, 36, 92)), (0.55, (30, 34, 76)), (1.0, (16, 22, 54))])
    cv.rect(x, y + int(h * 0.62), x + w, y + h, (14, 26, 54))
    cv.rect(x, y + int(h * 0.62), x + w, y + int(h * 0.62) + 1, (90, 120, 170))
    _stars(cv, x, y, w, h, [(0.08, 0.10), (0.16, 0.06), (0.24, 0.14),
                            (0.32, 0.08), (0.44, 0.12), (0.52, 0.06),
                            (0.60, 0.14), (0.68, 0.08), (0.76, 0.05),
                            (0.90, 0.12), (0.36, 0.20), (0.56, 0.22)])
    # moon
    cv.circle(x + 0.84 * w, y + 0.20 * h, 11, (245, 235, 200))
    cv.circle(x + 0.81 * w, y + 0.17 * h, 2, (225, 212, 175))
    cv.circle(x + 0.87 * w, y + 0.23 * h, 2, (225, 212, 175))
    # F-16 silhouette, nose right
    jet = [(0.14, 0.30), (0.20, 0.27), (0.30, 0.26), (0.52, 0.24),
           (0.62, 0.27), (0.58, 0.30), (0.48, 0.31), (0.40, 0.33),
           (0.36, 0.42), (0.30, 0.33), (0.22, 0.33), (0.16, 0.33)]
    cv.poly([(x + fx * w, y + fy * h) for (fx, fy) in jet], (10, 12, 20))
    # vertical stabilizer (tail fin) + wing line so it reads as a jet
    cv.poly([(x + 0.22 * w, y + 0.27 * h), (x + 0.26 * w, y + 0.16 * h),
             (x + 0.32 * w, y + 0.26 * h)], (10, 12, 20))
    cv.line(x + 0.34 * w, y + 0.33 * h, x + 0.365 * w, y + 0.405 * h,
            (120, 140, 180), 1)
    cv.circle(x + 0.15 * w, y + 0.30 * h, 2, (220, 50, 50))
    # distant second jet
    jet2 = [(0.70, 0.44), (0.74, 0.42), (0.80, 0.42), (0.84, 0.44),
            (0.80, 0.46), (0.76, 0.46), (0.74, 0.50), (0.72, 0.46)]
    cv.poly([(x + fx * w, y + fy * h) for (fx, fy) in jet2], (16, 20, 34))
    # drone boat
    cv.poly([(x + 0.22 * w, y + 0.74 * h), (x + 0.34 * w, y + 0.74 * h),
             (x + 0.32 * w, y + 0.79 * h), (x + 0.24 * w, y + 0.79 * h)],
            (200, 205, 215))
    cv.line(x + 0.28 * w, y + 0.74 * h, x + 0.28 * w, y + 0.66 * h,
            (200, 205, 215), 1)
    cv.circle(x + 0.28 * w, y + 0.65 * h, 2, (230, 60, 60))
    cv.line(x + 0.20 * w, y + 0.80 * h, x + 0.10 * w, y + 0.84 * h,
            (120, 150, 200), 1)
    cv.line(x + 0.36 * w, y + 0.80 * h, x + 0.46 * w, y + 0.84 * h,
            (120, 150, 200), 1)
    # waves
    for (fx0, fx1, fy) in [(0.05, 0.30, 0.84), (0.55, 0.85, 0.90),
                           (0.60, 0.95, 0.68), (0.08, 0.22, 0.94)]:
        cv.rect(x + fx0 * w, y + fy * h, x + fx1 * w, y + fy * h + 1,
                (70, 100, 150))


def scene_gambia(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + h,
             [(0.0, (252, 205, 115)), (0.55, (242, 175, 125)),
              (1.0, (232, 145, 115))])
    # Gambian flag stripes across the top
    bands = [(0.00, 0.33, (206, 17, 38)), (0.33, 0.42, WHITE),
             (0.42, 0.67, (12, 29, 89)), (0.67, 0.75, WHITE),
             (0.75, 1.00, (60, 152, 60))]
    for (f0, f1, c) in bands:
        cv.rect(x, y + f0 * 12, x + w, y + f1 * 12, c)
    # sun
    cv.circle(x + 0.80 * w, y + 0.30 * h, 14, (255, 240, 200))
    # ground
    cv.rect(x, y + int(h * 0.82), x + w, y + h, (46, 120, 70))
    cv.rect(x, y + int(h * 0.82), x + w, y + int(h * 0.82) + 2, (30, 95, 55))
    # ballot box
    bx, by, bw, bh = x + 0.28 * w, y + 0.48 * h, 0.24 * w, 0.32 * h
    cv.rect(bx - 2, by - 2, bx + bw + 2, by + bh + 2, NAVY)
    cv.rect(bx, by, bx + bw, by + bh, WHITE)
    cv.rect(bx + 0.18 * bw, by - 5, bx + 0.82 * bw, by - 2, (40, 40, 40))
    cv.poly([(bx + 0.22 * bw, by - 5), (bx + 0.55 * bw, by - 16),
             (bx + 0.72 * bw, by - 10), (bx + 0.45 * bw, by - 2)],
            (235, 235, 235))
    draw_text(cv, BOLD, bx + bw / 2, by + bh * 0.62, "VOTE", 15, NAVY,
              align="center")
    # voters
    for i, shirt in enumerate([(22, 35, 63), (200, 32, 32), (46, 120, 70),
                               (12, 29, 89)]):
        cx = x + (0.62 + 0.10 * i) * w
        cv.circle(cx, y + 0.68 * h, 6, (22, 35, 63))
        cv.poly([(cx - 8, y + 0.98 * h), (cx - 6, y + 0.76 * h),
                 (cx + 6, y + 0.76 * h), (cx + 8, y + 0.98 * h)], shirt)


def scene_ukraine(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + h, [(0.0, (62, 44, 100)), (1.0, (20, 26, 58))])
    _stars(cv, x, y, w, h, [(0.06, 0.08), (0.14, 0.16), (0.30, 0.07),
                            (0.42, 0.14), (0.58, 0.06), (0.78, 0.10),
                            (0.90, 0.06), (0.96, 0.18)])
    # cooling towers
    for (fx0, fx1, fy0) in [(0.08, 0.22, 0.68), (0.24, 0.36, 0.74)]:
        cv.poly([(x + fx0 * w, y + h), (x + (fx0 + 0.02) * w, y + fy0 * h),
                 (x + (fx1 - 0.02) * w, y + fy0 * h),
                 (x + fx1 * w, y + h)], (120, 125, 135))
    for (fx, fy, r) in [(0.15, 0.62, 5), (0.18, 0.56, 7), (0.30, 0.68, 5),
                        (0.32, 0.62, 4)]:
        cv.circle(x + fx * w, y + fy * h, r, (210, 210, 215))
    # city skyline
    buildings = [(0.40, 0.42, 0.10), (0.50, 0.55, 0.12), (0.62, 0.38, 0.10),
                 (0.72, 0.50, 0.12), (0.84, 0.44, 0.12)]
    for (fx, fh, fw) in buildings:
        cv.rect(x + fx * w, y + (1 - fh) * h, x + (fx + fw) * w, y + h,
                (12, 16, 34))
        for wy in range(3):
            for wx in range(2):
                cv.rect(x + (fx + 0.02 + wx * 0.04) * w,
                        y + (1 - fh + 0.06 + wy * 0.12) * h,
                        x + (fx + 0.04 + wx * 0.04) * w,
                        y + (1 - fh + 0.10 + wy * 0.12) * h, (255, 220, 120))
    cv.circle(x + 0.88 * w, y + 0.40 * h, 2, (230, 60, 60))
    # power pylon
    px0, px1 = x + 0.60 * w, x + 0.72 * w
    cv.line(px0, y + h, x + 0.66 * w, y + 0.45 * h, (40, 45, 60), 2)
    cv.line(px1, y + h, x + 0.66 * w, y + 0.45 * h, (40, 45, 60), 2)
    cv.line(x + 0.58 * w, y + 0.55 * h, x + 0.74 * w, y + 0.55 * h,
            (40, 45, 60), 2)
    cv.line(x + 0.60 * w, y + 0.64 * h, x + 0.72 * w, y + 0.64 * h,
            (40, 45, 60), 2)
    cv.line(x + 0.615 * w, y + 0.72 * h, x + 0.705 * w, y + 0.72 * h,
            (40, 45, 60), 2)
    # lightning bolt
    bolt = [(0.70, 0.28), (0.745, 0.42), (0.715, 0.42), (0.76, 0.56),
            (0.70, 0.40), (0.725, 0.40)]
    cv.poly([(x + fx * w, y + fy * h) for (fx, fy) in bolt], (255, 220, 60))


def scene_forthood(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + h,
             [(0.0, (255, 175, 85)), (0.6, (250, 125, 110)),
              (1.0, (225, 95, 120))])
    cv.circle(x + 0.78 * w, y + 0.32 * h, 10, (255, 240, 190))
    # courthouse
    cv.poly([(x + 0.10 * w, y + 0.48 * h), (x + 0.38 * w, y + 0.30 * h),
             (x + 0.66 * w, y + 0.48 * h)], (245, 240, 225))
    cv.rect(x + 0.12 * w, y + 0.48 * h, x + 0.64 * w, y + 0.88 * h,
            (245, 240, 225))
    for i in range(4):
        cx = x + (0.18 + 0.13 * i) * w
        cv.rect(cx, y + 0.50 * h, cx + 4, y + 0.86 * h, WHITE)
    cv.rect(x + 0.08 * w, y + 0.88 * h, x + 0.68 * w, y + 0.93 * h,
            (200, 195, 185))
    cv.rect(x + 0.05 * w, y + 0.93 * h, x + 0.71 * w, y + 0.98 * h,
            (180, 175, 165))
    # US flag
    cv.line(x + 0.85 * w, y + 0.28 * h, x + 0.85 * w, y + 0.90 * h,
            (90, 90, 90), 1)
    cv.rect(x + 0.85 * w, y + 0.28 * h, x + 0.98 * w, y + 0.42 * h,
            (200, 32, 32))
    cv.rect(x + 0.85 * w, y + 0.31 * h, x + 0.98 * w, y + 0.33 * h, WHITE)
    cv.rect(x + 0.85 * w, y + 0.36 * h, x + 0.98 * w, y + 0.38 * h, WHITE)
    cv.rect(x + 0.85 * w, y + 0.28 * h, x + 0.90 * w, y + 0.35 * h,
            (30, 50, 120))


def scene_delhi(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + h,
             [(0.0, (250, 205, 120)), (1.0, (225, 140, 90))])
    # domed building
    cv.rect(x + 0.25 * w, y + 0.52 * h, x + 0.72 * w, y + 0.92 * h,
            (210, 170, 120))
    # dome: top half of an ellipse, lighter than the drum, with a finial
    cv.ellipse_cap(x + 0.485 * w, y + 0.52 * h, int(0.15 * w),
                   int(0.16 * h), y + int(0.34 * h), y + int(0.52 * h),
                   (222, 182, 128))
    cv.line(x + 0.485 * w, y + 0.36 * h, x + 0.485 * w, y + 0.28 * h,
            (120, 90, 50), 1)
    cv.circle(x + 0.485 * w, y + 0.27 * h, 2, (120, 90, 50))
    # drum under the dome, darker, with a shadow line at its base
    cv.rect(x + 0.335 * w, y + 0.52 * h, x + 0.635 * w, y + 0.60 * h,
            (182, 138, 88))
    cv.rect(x + 0.335 * w, y + 0.60 * h, x + 0.635 * w, y + 0.60 * h + 2,
            (140, 105, 60))
    for i in range(3):
        cx = x + (0.32 + 0.14 * i) * w
        cv.rect(cx, y + 0.60 * h, cx + 4, y + 0.90 * h, (245, 240, 225))
    cv.rect(x + 0.20 * w, y + 0.92 * h, x + 0.77 * w, y + h, (150, 120, 80))
    # Indian flag (left)
    cv.line(x + 0.08 * w, y + 0.22 * h, x + 0.08 * w, y + 0.92 * h,
            (90, 90, 90), 1)
    cv.rect(x + 0.08 * w, y + 0.22 * h, x + 0.24 * w, y + 0.26 * h,
            (255, 153, 51))
    cv.rect(x + 0.08 * w, y + 0.26 * h, x + 0.24 * w, y + 0.30 * h, WHITE)
    cv.rect(x + 0.08 * w, y + 0.30 * h, x + 0.24 * w, y + 0.34 * h,
            (19, 136, 8))
    cv.circle(x + 0.16 * w, y + 0.28 * h, 2, NAVY)
    # Russian flag (right)
    cv.line(x + 0.90 * w, y + 0.22 * h, x + 0.90 * w, y + 0.92 * h,
            (90, 90, 90), 1)
    cv.rect(x + 0.74 * w, y + 0.22 * h, x + 0.90 * w, y + 0.26 * h, WHITE)
    cv.rect(x + 0.74 * w, y + 0.26 * h, x + 0.90 * w, y + 0.30 * h,
            (0, 57, 166))
    cv.rect(x + 0.74 * w, y + 0.30 * h, x + 0.90 * w, y + 0.34 * h,
            (213, 0, 50))


def scene_riyadh(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + h, [(0.0, (26, 40, 82)), (1.0, (8, 10, 24))])
    _stars(cv, x, y, w, h, [(0.08, 0.10), (0.20, 0.06), (0.34, 0.14),
                            (0.55, 0.08), (0.86, 0.10), (0.94, 0.22)])
    # skyline
    towers = [(0.04, 0.45, 0.12), (0.18, 0.60, 0.12), (0.32, 0.52, 0.12),
              (0.46, 0.68, 0.14), (0.62, 0.55, 0.12), (0.76, 0.62, 0.12),
              (0.88, 0.48, 0.12)]
    for (fx, fh, fw) in towers:
        cv.rect(x + fx * w, y + (1 - fh) * h, x + (fx + fw) * w, y + h,
                (10, 14, 30))
        for wy in range(3):
            cv.rect(x + (fx + 0.03) * w, y + (1 - fh + 0.08 + wy * 0.14) * h,
                    x + (fx + 0.06) * w, y + (1 - fh + 0.12 + wy * 0.14) * h,
                    (255, 220, 120))
    # pointed tower (Kingdom Centre style)
    cv.poly([(x + 0.46 * w, y + 0.32 * h), (x + 0.53 * w, y + 0.14 * h),
             (x + 0.60 * w, y + 0.32 * h)], (10, 14, 30))
    # interceptor flash
    fx, fy = x + 0.70 * w, y + 0.30 * h
    cv.circle(fx, fy, 8, (255, 220, 90))
    cv.circle(fx, fy, 4, WHITE)
    for (dx, dy) in [(1, 1), (1, -1), (-1, 1), (-1, -1), (1, 0), (-1, 0)]:
        cv.line(fx, fy, fx + dx * 14, fy + dy * 14, (255, 240, 180), 1)
    # smoke trail + missile dot
    cv.line(x + 0.70 * w, y + 0.32 * h, x + 0.62 * w, y + 0.48 * h,
            (150, 155, 170), 2)
    cv.line(x + 0.62 * w, y + 0.48 * h, x + 0.55 * w, y + 0.60 * h,
            (150, 155, 170), 2)
    cv.circle(x + 0.55 * w, y + 0.60 * h, 2, (255, 140, 60))


def scene_doha(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + h,
             [(0.0, (45, 145, 155)), (1.0, (235, 195, 115))])
    cv.circle(x + 0.16 * w, y + 0.24 * h, 8, (255, 240, 190))
    # skyline
    towers = [(0.04, 0.42, 0.10), (0.16, 0.58, 0.10), (0.28, 0.48, 0.10),
              (0.40, 0.66, 0.12), (0.54, 0.52, 0.10)]
    for (fx, fh, fw) in towers:
        cv.rect(x + fx * w, y + (1 - fh) * h, x + (fx + fw) * w, y + h,
                (20, 80, 95))
        for wy in range(3):
            cv.rect(x + (fx + 0.03) * w, y + (1 - fh + 0.08 + wy * 0.14) * h,
                    x + (fx + 0.06) * w, y + (1 - fh + 0.12 + wy * 0.14) * h,
                    (255, 220, 120))
    # twisted tower
    cv.poly([(x + 0.40 * w, y + h), (x + 0.43 * w, y + 0.30 * h),
             (x + 0.50 * w, y + 0.30 * h), (x + 0.52 * w, y + h)],
            (20, 80, 95))
    # globe
    gx, gy, gr = x + 0.78 * w, y + 0.58 * h, 15
    cv.circle(gx, gy, gr + 2, (20, 80, 110))
    cv.circle(gx, gy, gr, (40, 110, 160))
    cv.ellipse_outline(gx, gy, 7, gr, (140, 190, 220), 1)
    cv.ellipse_outline(gx, gy, gr, 7, (140, 190, 220), 1)
    cv.line(gx - gr, gy, gx + gr, gy, (140, 190, 220), 1)


def scene_spicejet(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + h,
             [(0.0, (58, 128, 196)), (0.6, (110, 172, 224)),
              (1.0, (178, 212, 240))])
    cv.ellipse(x + 0.20 * w, y + 0.18 * h, 18, 6, WHITE)
    cv.ellipse(x + 0.72 * w, y + 0.12 * h, 22, 7, WHITE)
    # plane: dark navy fuselage + red tail so it pops on the blue sky
    cv.poly([(x + 0.15 * w, y + 0.45 * h), (x + 0.75 * w, y + 0.40 * h),
             (x + 0.88 * w, y + 0.45 * h), (x + 0.75 * w, y + 0.52 * h),
             (x + 0.20 * w, y + 0.55 * h)], (24, 42, 72))
    # orange cheatline along the fuselage
    cv.line(x + 0.19 * w, y + 0.50 * h, x + 0.76 * w, y + 0.46 * h,
            (235, 120, 30), 2)
    cv.poly([(x + 0.78 * w, y + 0.42 * h), (x + 0.84 * w, y + 0.26 * h),
             (x + 0.88 * w, y + 0.42 * h)], (200, 40, 40))
    cv.poly([(x + 0.45 * w, y + 0.50 * h), (x + 0.56 * w, y + 0.64 * h),
             (x + 0.48 * w, y + 0.64 * h)], (16, 32, 56))
    for i in range(3):
        cv.circle(x + (0.30 + 0.12 * i) * w, y + 0.47 * h, 1,
                  (240, 240, 240))
    # runway
    cv.rect(x, y + int(h * 0.82), x + w, y + h, (120, 125, 130))
    for i in range(4):
        cv.rect(x + (0.08 + 0.22 * i) * w, y + int(h * 0.90),
                x + (0.16 + 0.22 * i) * w, y + int(h * 0.90) + 2, WHITE)


def scene_fujian(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + h,
             [(0.0, (95, 95, 105)), (0.6, (125, 95, 85)),
              (1.0, (225, 125, 65))])
    # smoke
    for (fx, fy, r) in [(0.38, 0.22, 5), (0.50, 0.16, 7), (0.62, 0.22, 5),
                        (0.46, 0.28, 4)]:
        cv.circle(x + fx * w, y + fy * h, r, (140, 140, 145))
    # tunnel arch (clipped to the scene: never spills into the card text)
    cv.ellipse_cap(x + 0.50 * w, y + 0.98 * h, int(0.34 * w), int(0.72 * h),
                   y, y + h, (35, 35, 40))
    cv.ellipse_cap(x + 0.50 * w, y + 0.98 * h, int(0.26 * w), int(0.55 * h),
                   y, y + h, (60, 60, 68))
    # road + dashes
    cv.rect(x, y + int(h * 0.90), x + w, y + h, (45, 45, 50))
    for i in range(4):
        cv.rect(x + (0.06 + 0.24 * i) * w, y + int(h * 0.94),
                x + (0.14 + 0.24 * i) * w, y + int(h * 0.94) + 2,
                (220, 220, 220))
    # emergency lights
    for i in range(5):
        cv.circle(x + (0.30 + 0.10 * i) * w, y + 0.34 * h, 2, (255, 80, 40))
    # big in-scene number
    draw_text(cv, BOLD, x + w / 2, y + 0.62 * h, "26", 30, WHITE,
              align="center")


def scene_bitcoin(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + h, [(0.0, (205, 65, 65)), (1.0, (65, 22, 32))])
    # big in-scene number, top left
    draw_text(cv, BOLD, x + 0.06 * w, y + 0.26 * h, "<$45K", 20, WHITE)
    # coin
    cx, cy = x + 0.30 * w, y + 0.58 * h
    cv.circle(cx, cy, 20, (200, 150, 40))
    cv.circle(cx, cy, 17, (235, 180, 60))
    draw_text(cv, BOLD, cx, cy + 9, "B", 24, (90, 60, 10), align="center")
    # falling chart
    pts = [(0.55, 0.30), (0.62, 0.38), (0.68, 0.34), (0.76, 0.48),
           (0.84, 0.58), (0.92, 0.68)]
    for i in range(len(pts) - 1):
        cv.line(x + pts[i][0] * w, y + pts[i][1] * h,
                x + pts[i + 1][0] * w, y + pts[i + 1][1] * h, WHITE, 2)
    for (fx, fy) in pts:
        cv.circle(x + fx * w, y + fy * h, 2, WHITE)


def scene_sydney(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + h,
             [(0.0, (255, 185, 65)), (1.0, (255, 235, 125))])
    # sun + rays
    sx, sy = x + 0.80 * w, y + 0.28 * h
    cv.circle(sx, sy, 14, (255, 245, 200))
    for a in range(0, 360, 45):
        rad = math.radians(a)
        cv.line(sx + 18 * math.cos(rad), sy + 18 * math.sin(rad),
                sx + 24 * math.cos(rad), sy + 24 * math.sin(rad),
                (255, 245, 200), 2)
    # dry hills (clipped to the scene: never spills into the card text)
    cv.ellipse_cap(x + 0.30 * w, y + 1.02 * h, int(0.38 * w), int(0.30 * h),
                   y, y + h, (165, 120, 70))
    cv.ellipse_cap(x + 0.75 * w, y + 1.05 * h, int(0.35 * w), int(0.28 * h),
                   y, y + h, (140, 100, 55))
    # thermometer
    tx = x + 0.86 * w
    cv.rect(tx - 3, y + 0.32 * h, tx + 3, y + 0.72 * h, WHITE)
    cv.rect(tx - 2, y + 0.50 * h, tx + 2, y + 0.72 * h, (220, 40, 40))
    cv.circle(tx, y + 0.74 * h, 6, (220, 40, 40))
    for i in range(3):
        cv.rect(tx + 4, y + (0.36 + 0.10 * i) * h, tx + 8,
                y + (0.36 + 0.10 * i) * h + 1, (90, 60, 30))
    # big in-scene number
    draw_text(cv, BOLD, x + 0.06 * w, y + 0.28 * h, "40°C", 22, WHITE)


def scene_nvidia(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + h, [(0.0, (32, 48, 84)), (1.0, (92, 97, 108))])
    # chip
    cx, cy, cw, ch = x + 0.16 * w, y + 0.24 * h, int(0.30 * w), int(0.46 * h)
    for i in range(4):
        cv.rect(cx + 6 + i * 10, cy - 5, cx + 12 + i * 10, cy, (200, 170, 80))
        cv.rect(cx + 6 + i * 10, cy + ch, cx + 12 + i * 10, cy + ch + 5,
                (200, 170, 80))
        cv.rect(cx - 5, cy + 6 + i * 8, cx, cy + 12 + i * 8, (200, 170, 80))
        cv.rect(cx + cw, cy + 6 + i * 8, cx + cw + 5, cy + 12 + i * 8,
                (200, 170, 80))
    cv.rect(cx, cy, cx + cw, cy + ch, (15, 18, 28))
    cv.rect(cx + 6, cy + 6, cx + cw - 6, cy + ch - 6, (40, 50, 70))
    draw_text(cv, BOLD, cx + cw / 2, cy + ch / 2 + 4, "NV", 11, WHITE,
              align="center")
    # documents
    cv.rect(x + 0.56 * w, y + 0.18 * h, x + 0.76 * w, y + 0.48 * h,
            (245, 245, 240))
    cv.rect(x + 0.64 * w, y + 0.34 * h, x + 0.84 * w, y + 0.64 * h,
            (235, 235, 230))
    for i in range(3):
        cv.rect(x + 0.59 * w, y + (0.24 + 0.07 * i) * h,
                x + 0.73 * w, y + (0.24 + 0.07 * i) * h + 2, (150, 150, 150))
        cv.rect(x + 0.67 * w, y + (0.40 + 0.07 * i) * h,
                x + 0.81 * w, y + (0.40 + 0.07 * i) * h + 2, (150, 150, 150))
    draw_text(cv, BOLD, x + 0.59 * w, y + 0.44 * h, "10-Q", 9, RED_DK)
    cv.rect(x + 0.64 * w, y + 0.62 * h, x + 0.82 * w, y + 0.62 * h + 2, RED)


def scene_chess(cv, x, y, w, h):
    cv.vgrad(x, y, x + w, y + h,
             [(0.0, (246, 236, 212)), (1.0, (182, 142, 102))])
    # board 4x4
    bx, by, cell = x + 0.08 * w, y + 0.34 * h, 14
    cv.rect(bx - 2, by - 2, bx + cell * 4 + 2, by + cell * 4 + 2, (40, 30, 20))
    for r in range(4):
        for c in range(4):
            col = (60, 45, 35) if (r + c) % 2 == 0 else (240, 225, 200)
            cv.rect(bx + c * cell, by + r * cell,
                    bx + (c + 1) * cell, by + (r + 1) * cell, col)
    # pieces: dark pawn, dark king, white pawn
    px, py = x + 0.60 * w, y + 0.62 * h
    cv.circle(px, py - 10, 5, (30, 30, 30))
    cv.poly([(px - 7, py + 6), (px - 4, py - 6), (px + 4, py - 6),
             (px + 7, py + 6)], (30, 30, 30))
    kx, ky = x + 0.78 * w, y + 0.52 * h
    cv.circle(kx, ky - 12, 5, (30, 30, 30))
    cv.rect(kx - 1, ky - 20, kx + 1, ky - 8, (30, 30, 30))
    cv.rect(kx - 5, ky - 16, kx + 5, ky - 14, (30, 30, 30))
    cv.poly([(kx - 8, ky + 8), (kx - 5, ky - 8), (kx + 5, ky - 8),
             (kx + 8, ky + 8)], (30, 30, 30))
    wx, wy = x + 0.60 * w, y + 0.88 * h
    cv.circle(wx, wy - 8, 4, (245, 240, 230))
    cv.poly([(wx - 6, wy + 4), (wx - 3, wy - 5), (wx + 3, wy - 5),
             (wx + 6, wy + 4)], (245, 240, 230))
    # big in-scene score
    draw_text(cv, BOLD, x + 0.52 * w, y + 0.24 * h, "5½–3½", 19, (40, 30, 20))


SCENES = {
    "f16": scene_f16, "gambia": scene_gambia, "ukraine": scene_ukraine,
    "forthood": scene_forthood, "delhi": scene_delhi, "riyadh": scene_riyadh,
    "doha": scene_doha, "spicejet": scene_spicejet, "fujian": scene_fujian,
    "bitcoin": scene_bitcoin, "sydney": scene_sydney, "nvidia": scene_nvidia,
    "chess": scene_chess,
}


# -------------------------------------------------------------------- map
MAP_LAND_POLYS = [
    [(18, 16), (48, 8), (85, 10), (105, 18), (98, 30), (82, 26), (72, 36),
     (58, 44), (42, 38), (28, 30), (14, 24)],                       # N America
    [(88, 4), (100, 2), (106, 6), (96, 10)],                        # Greenland
    [(68, 46), (88, 44), (98, 50), (93, 64), (78, 68), (68, 56)],  # S America
    [(163, 30), (192, 26), (212, 32), (207, 48), (192, 60), (173, 53),
     (163, 42)],                                                    # Africa
    [(172, 16), (196, 10), (212, 14), (207, 24), (188, 24), (176, 20)],  # Europe
    [(212, 12), (265, 6), (315, 10), (340, 18), (325, 30), (295, 36),
     (265, 32), (238, 26), (218, 20)],                              # Asia
    [(295, 53), (325, 50), (335, 58), (315, 66), (295, 62)],        # Australia
]

# story number -> (map x, map y) in the 360x72 map box
MAP_PINS = {
    1: (262, 28), 2: (170, 46), 3: (210, 18), 4: (48, 30), 5: (270, 32),
    6: (246, 38), 7: (258, 31), 8: (282, 42), 9: (312, 28), 10: (68, 24),
    11: (318, 60), 12: (26, 28), 13: (194, 20),
}


def draw_map(cv, x, y, w, h):
    cv.rect(x, y, x + w, y + h, MAP_SEA)
    for poly in MAP_LAND_POLYS:
        cv.poly([(x + fx, y + fy) for (fx, fy) in poly], MAP_LAND)
    for n, (px, py) in MAP_PINS.items():
        cv.circle(x + px, y + py, 6, RED)
        draw_text(cv, BOLD, x + px, y + py + 3, str(n), 7, WHITE,
                  align="center")


# ----------------------------------------------------------------- layout
# Vertical budget (sums to 1024):
#   masthead 0–88 | ticker 88–114 | UTC 114–134 | stats 134–206
#   heroes 206–496 | grid 496–848 (2 x 176) | map 848–946
#   DATE CHECK 946–998 | footer 998–1024


def draw_masthead(cv):
    cv.rect(0, 0, W, 88, NAVY)
    cv.rect(0, 86, W, 88, GOLD)
    draw_text(cv, BOLD, 12, 20, "THE WORLD IN ONE DAY", 13, GOLD)
    draw_text(cv, BOLD, 1012, 20,
              "30 SOURCED STORIES · 6 CONTINENTS · ALL 5 DEC 2026 · UTC",
              11, WHITE, align="right")
    px = fit_px(BOLD, "Saturday 5 December 2026", 72, 1000)
    draw_text(cv, BOLD, W / 2, 76, "Saturday 5 December 2026", px, WHITE,
              align="center")


def draw_ticker(cv):
    cv.rect(0, 88, W, 114, CREAM)
    px = fit_px(ITAL, TICKER, 13, 1000)
    draw_text(cv, ITAL, W / 2, 106, TICKER, px, RED_DK, align="center")


def draw_utc(cv):
    cv.hgrad(0, 114, W, 134, [(0.0, (247, 236, 200)), (1.0, (239, 212, 138))])
    px = fit_px(BOLD, UTC_LINE, 9.5, 1000)
    draw_text(cv, BOLD, W / 2, 128, UTC_LINE, px, NAVY, align="center")


def draw_stats(cv):
    cv.rect(0, 134, W, 206, WHITE)
    draw_text(cv, BOLD, W / 2, 146, "SATURDAY IN NUMBERS", 9, RED,
              align="center")
    col_w = 1000.0 / 6
    for i in range(1, 6):
        x = int(12 + i * col_w)
        cv.rect(x, 152, x + 1, 202, LGREY)
    for i, (label, num, sub) in enumerate(STATS):
        cx = 12 + col_w * (i + 0.5)
        draw_text(cv, BOLD, cx, 163, label, 9, RED, align="center")
        draw_text(cv, BOLD, cx, 188, num, 30, NAVY, align="center")
        draw_text(cv, REG, cx, 201, sub, 8.5, GREY, align="center")


def draw_hero(cv, h, x, y0):
    w = 328
    y1 = y0 + 290
    cv.rect(x, y0, x + w, y1, WHITE)
    # border
    cv.rect(x, y0, x + w, y0 + 1, LGREY)
    cv.rect(x, y1 - 1, x + w, y1, LGREY)
    cv.rect(x, y0, x + 1, y1, LGREY)
    cv.rect(x + w - 1, y0, x + w, y1, LGREY)
    SCENES[h["scene"]](cv, x, y0, w, 130)
    badge(cv, x + 14, y0 + 14, h["n"], r=11)
    if h["label"]:
        label_pill(cv, x + w - 6, y0 + 122, h["label"])
    ix = x + 8
    iw = w - 16
    draw_text(cv, BOLD, ix, y0 + 146, h["cat"], 11, RED)
    lines = wrap(BOLD, h["head"], 20, iw)
    draw_block(cv, BOLD, ix, y0 + 170, lines, 20, DARK, 23,
               max_lines=2, label="hero %d headline" % h["n"])
    lines = wrap(REG, h["body"], 11.5, iw)
    draw_block(cv, REG, ix, y0 + 211, lines, 11.5, DARK, 14,
               max_lines=3, label="hero %d body" % h["n"])
    why = "WHY IT MATTERS — " + h["why"]
    lines = wrap(ITAL, why, 11, iw)
    draw_block(cv, ITAL, ix, y0 + 257, lines, 11, RED_DK, 13.5,
               max_lines=2, label="hero %d why" % h["n"])
    # bottom row: source left, pill right
    pw = pill(cv, x + w - 8, y0 + 268, h["pill"][0], 9, BOLD,
              h["pill"][1], h["pill"][2])
    pill_start = x + w - 8 - pw
    if len(lines) == 2 and REG.width(lines[-1], 11) > pill_start - ix - 6:
        warn("hero %d: WHY last line reaches the pill zone" % h["n"])
    src_w = REG.width(h["src"], 10)
    if src_w > pill_start - ix - 8:
        warn("hero %d: source line too wide for pill" % h["n"])
    draw_text(cv, REG, ix, y0 + 284, h["src"], 10, GREY)


def draw_grid_card(cv, c, x, y0):
    w = 192
    y1 = y0 + 176
    cv.rect(x, y0, x + w, y1, WHITE)
    cv.rect(x, y0, x + w, y0 + 1, LGREY)
    cv.rect(x, y1 - 1, x + w, y1, LGREY)
    cv.rect(x, y0, x + 1, y1, LGREY)
    cv.rect(x + w - 1, y0, x + w, y1, LGREY)
    SCENES[c["scene"]](cv, x, y0, w, 66)
    badge(cv, x + 11, y0 + 11, c["n"], r=9)
    if c["label"]:
        label_pill(cv, x + w - 5, y0 + 58, c["label"])
    ix = x + 6
    iw = w - 12
    draw_text(cv, BOLD, ix, y0 + 80, c["cat"], 9, RED)
    lines = wrap(BOLD, c["head"], 16, iw)
    draw_block(cv, BOLD, ix, y0 + 99, lines, 16, DARK, 19,
               max_lines=2, label="card %d headline" % c["n"])
    lines = wrap(REG, c["body"], 10.5, iw)
    draw_block(cv, REG, ix, y0 + 133, lines, 10.5, DARK, 12.5,
               max_lines=3, label="card %d body" % c["n"])
    pw = pill(cv, x + w - 6, y0 + 159, c["pill"][0], 9, BOLD,
              c["pill"][1], c["pill"][2])
    pill_start = x + w - 6 - pw
    if len(lines) == 3 and REG.width(lines[-1], 10.5) > pill_start - ix - 6:
        warn("card %d: body last line reaches the pill zone" % c["n"])
    draw_text(cv, REG, ix, y0 + 171, c["src"], 9.5, GREY)


def draw_map_row(cv):
    cv.rect(0, 848, W, 946, WHITE)
    draw_text(cv, BOLD, 12, 862, "WHERE IT HAPPENED", 11, RED)
    draw_text(cv, REG, 372, 862, "PINS 1–13", 9, GREY, align="right")
    draw_map(cv, 12, 866, 360, 72)
    draw_text(cv, REG, 12, 944,
              "All 6 inhabited continents · pins match stories 1–13",
              8.5, GREY)
    draw_text(cv, BOLD, 384, 862,
              "ALSO ON SATURDAY 5 DECEMBER · 17 MORE", 11, RED)
    col_a = ALSO[:9]
    col_b = ALSO[9:]
    for col, x0 in ((col_a, 384), (col_b, 704)):
        for i, (n, topic, head, outlet) in enumerate(col):
            baseline = 872 + i * 9
            segs = [(BOLD, 9, RED, "%d " % n),
                    (BOLD, 9, DARK, topic + " — "),
                    (REG, 9, DARK, head + " "),
                    (REG, 9, GREY, "(%s)" % outlet)]
            wd = sum(f.width(s, px) for (f, px, _c, s) in segs)
            if wd > 308:
                warn("also-on %d too wide (%.0fpx): %s" % (n, wd, head))
            draw_rich(cv, segs, x0, baseline)


def draw_date_check(cv):
    cv.rect(12, 946, 1012, 998, WHITE)
    cv.rect(12, 946, 1012, 948, RED)
    cv.rect(12, 996, 1012, 998, RED)
    cv.rect(12, 946, 14, 998, RED)
    cv.rect(1010, 946, 1012, 998, RED)
    draw_text(cv, BOLD, 22, 962, "DATE CHECK — NOT 5 DECEMBER, SO LEFT OUT:",
              11, RED)
    dc = " · ".join(DATE_CHECK)
    px = 8.5
    lines = wrap(REG, dc, px, 968)
    while len(lines) > 2 and px > 6.5:
        px -= 0.5
        lines = wrap(REG, dc, px, 968)
    if len(lines) > 2:
        warn("DATE CHECK still %d lines at %.1fpx" % (len(lines), px))
    for i, ln in enumerate(lines[:2]):
        draw_text(cv, REG, 22, 978 + i * 10, ln, px, DARK)
    return px


def draw_footer(cv):
    cv.rect(0, 998, W, 1024, NAVY)
    px = fit_px(REG, FOOTER, 9.5, 1000)
    draw_text(cv, REG, W / 2, 1014, FOOTER, px, WHITE, align="center")


# -------------------------------------------------------------------- png
def write_png(path, cv):
    raw = bytearray()
    for y in range(cv.h):
        raw.append(0)
        raw += cv.buf[y * cv.w * 3:(y + 1) * cv.w * 3]
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
           chunk(b"IDAT", comp) + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def _all_strings():
    out = [TICKER, UTC_LINE, FOOTER, "Saturday 5 December 2026",
           "THE WORLD IN ONE DAY",
           "30 SOURCED STORIES · 6 CONTINENTS · ALL 5 DEC 2026 · UTC",
           "SATURDAY IN NUMBERS", "WHERE IT HAPPENED", "PINS 1–13",
           "All 6 inhabited continents · pins match stories 1–13",
           "ALSO ON SATURDAY 5 DECEMBER · 17 MORE",
           "DATE CHECK — NOT 5 DECEMBER, SO LEFT OUT:"]
    for (a, b, c) in STATS:
        out += [a, b, c]
    for h in HEROES:
        out += [h["cat"], h["head"], h["body"], "WHY IT MATTERS — " + h["why"],
                h["src"], h["pill"][0]]
        if h["label"]:
            out.append(h["label"])
    for c in GRID:
        out += [c["cat"], c["head"], c["body"], c["src"], c["pill"][0]]
        if c["label"]:
            out.append(c["label"])
        if c["insc"]:
            out.append(c["insc"])
    for (n, t, hd, o) in ALSO:
        out += [str(n), t, hd, o]
    out += DATE_CHECK
    out += ["VOTE", "B", "NV", "10-Q", "26", "<$45K", "40°C", "5½–3½"]
    return out


def build():
    # glyph coverage check: every char used must exist in all three faces
    missing = set()
    for s in _all_strings():
        for ch in s:
            for f in (REG, BOLD, ITAL):
                if not f.has(ord(ch)):
                    missing.add(ch)
    if missing:
        warn("missing glyphs: %r" % sorted(missing))
    cv = Canvas(W, H)
    draw_masthead(cv)
    draw_ticker(cv)
    draw_utc(cv)
    draw_stats(cv)
    for i, h in enumerate(HEROES):
        draw_hero(cv, h, 12 + i * 336, 206)
    for r in range(2):
        for c in range(5):
            draw_grid_card(cv, GRID[r * 5 + c], 12 + c * 202, 496 + r * 176)
    draw_map_row(cv)
    dc_px = draw_date_check(cv)
    draw_footer(cv)
    return cv, dc_px


def main():
    cv, dc_px = build()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", os.path.join(_HERE, "out"))
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, cv)
    extra = os.environ.get("OUTPUT_DIR")
    if extra:
        os.makedirs(extra, exist_ok=True)
        write_png(os.path.join(extra, "entry.png"), cv)
    print("wrote %s (%d bytes), date-check font %.1fpx" % (path, size, dc_px))
    print("warnings: %d" % len(WARNINGS))
    for wmsg in WARNINGS:
        print("  WARN:", wmsg)


if __name__ == "__main__":
    main()
