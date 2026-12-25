"""Draws headlines/static/headlines/backdrop.svg: a newsroom (left) and a shopping mall (right), flat and muted.

    python tools/make_backdrop.py
"""

import random
from pathlib import Path

random.seed(7)
W, H = 1920, 1200
FLOOR_Y = 860
out = []
add = out.append

WALL, WALL2, FLOOR, LINE = "#E4E9E2", "#D9E0D7", "#CFD7CC", "#BCC6BA"
INK, INK2 = "#2B3747", "#3E4C5E"
GREEN, GREEN_L, GREEN_XL = "#0B5D3B", "#6E9E86", "#A9C6B6"
WARM, WARM_L = "#B5543A", "#D9A08E"
GLASS, GLASS_D = "#E9F0EC", "#C9D7D0"


def rect(x, y, w, h, fill, rx=0, op=1, stroke=None, sw=0):
    s = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
    o = f' opacity="{op}"' if op != 1 else ""
    add(f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="{rx}" fill="{fill}"{o}{s}/>')


def line(x1, y1, x2, y2, stroke, sw=2, op=1, cap="round"):
    o = f' opacity="{op}"' if op != 1 else ""
    add(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{stroke}" stroke-width="{sw}" '
        f'stroke-linecap="{cap}"{o}/>')


def text(x, y, s, size, fill, weight=700, anchor="start", op=1):
    o = f' opacity="{op}"' if op != 1 else ""
    add(f'<text x="{x:.0f}" y="{y:.0f}" font-family="Arial Narrow, Arial, sans-serif" font-size="{size}" '
        f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{o}>{s}</text>')


def person(x, y, scale=1.0, color=INK2, bag=None):
    """A simple standing figure; feet at (x, y)."""
    h = 150 * scale
    add(f'<circle cx="{x:.0f}" cy="{y - h + 14 * scale:.0f}" r="{13 * scale:.1f}" fill="{color}"/>')
    rect(x - 15 * scale, y - h + 30 * scale, 30 * scale, 62 * scale, color, rx=10 * scale)
    rect(x - 12 * scale, y - h + 88 * scale, 10 * scale, 62 * scale, color, rx=4)
    rect(x + 2 * scale, y - h + 88 * scale, 10 * scale, 62 * scale, color, rx=4)
    if bag:
        rect(x + 16 * scale, y - h + 70 * scale, 22 * scale, 26 * scale, bag, rx=3)
        add(f'<path d="M{x + 20 * scale:.0f} {y - h + 70 * scale:.0f} q{7 * scale:.0f} -{14 * scale:.0f} '
            f'{14 * scale:.0f} 0" stroke="{bag}" stroke-width="{2.5 * scale:.1f}" fill="none"/>')


add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMax slice">')
add("<title>A newsroom and a shopping mall</title>")

# ---- room shell ----
rect(0, 0, W, FLOOR_Y, WALL)
rect(0, 0, W, 70, WALL2)
for x in range(60, W, 160):  # ceiling lights
    rect(x, 70, 90, 8, "#F7F9F6", rx=4)
rect(0, FLOOR_Y, W, H - FLOOR_Y, FLOOR)
for i in range(1, 9):  # floor tiles in perspective
    y = FLOOR_Y + (H - FLOOR_Y) * (i / 9) ** 1.6
    line(0, y, W, y, LINE, 1.5, 0.7)
for x in range(-600, W + 600, 140):
    line(W / 2 + (x - W / 2) * 0.35, FLOOR_Y, x, H, LINE, 1.5, 0.6)

# =====================================================================================================================
# NEWSROOM (left)
# =====================================================================================================================
rect(40, 120, 820, 370, "#CBD3CA", rx=6)  # video wall frame
screens = [(60, 140), (330, 140), (600, 140), (60, 320), (330, 320), (600, 320)]
for i, (x, y) in enumerate(screens):
    rect(x, y, 250, 150, INK, rx=4)
    if i == 0:  # LIVE + headline bars
        rect(x + 14, y + 14, 58, 24, WARM, rx=3)
        text(x + 43, y + 32, "LIVE", 17, "#FFFFFF", anchor="middle")
        for j, w in enumerate((200, 170, 120)):
            rect(x + 14, y + 54 + j * 26, w, 12, "#8FA3B8", rx=3)
    elif i == 1:  # a map
        add(f'<path d="M{x + 40} {y + 95} q30 -60 80 -40 q30 -30 70 0 q30 10 20 50 q-20 30 -60 20 q-40 25 -80 5 '
            f'q-40 -5 -30 -35z" fill="{GREEN_L}" opacity=".85"/>')
        add(f'<circle cx="{x + 150}" cy="{y + 70}" r="7" fill="{WARM_L}"/>')
    elif i == 2:  # a chart
        pts = " ".join(f"{x + 20 + k * 26},{y + 120 - random.randint(10, 80)}" for k in range(9))
        add(f'<polyline points="{pts}" fill="none" stroke="{GREEN_XL}" stroke-width="5" stroke-linejoin="round"/>')
        line(x + 20, y + 128, x + 232, y + 128, "#8FA3B8", 2)
    elif i == 3:  # a presenter
        rect(x, y, 250, 150, "#33465A", rx=4)
        add(f'<circle cx="{x + 125}" cy="{y + 60}" r="24" fill="#9FB0C2"/>')
        rect(x + 85, y + 88, 80, 62, "#9FB0C2", rx=18)
        rect(x, y + 118, 250, 32, GREEN, rx=0)
        rect(x + 14, y + 128, 150, 12, "#DDE8E2", rx=3)
    else:  # columns of text
        for j in range(5):
            rect(x + 16, y + 18 + j * 24, random.randint(130, 215), 10, "#7F93A8", rx=3)
rect(40, 490, 820, 10, "#BAC4B8")

for k, (cx, label) in enumerate(((205, "KHI"), (450, "LHR"), (695, "ISB"))):  # wall clocks
    add(f'<circle cx="{cx}" cy="560" r="30" fill="#F4F6F2" stroke="{INK2}" stroke-width="4"/>')
    line(cx, 560, cx, 540, INK2, 3)
    line(cx, 560, cx + 12 + k * 3, 566, INK2, 3)
    text(cx, 614, label, 18, INK2, anchor="middle")

for row, (y, scale) in enumerate(((760, 0.9), (880, 1.05))):  # desks with monitors
    for k in range(3 if row == 0 else 2):
        x = 70 + k * 270 + (80 if row else 0)
        w = 230 if row == 0 else 300
        rect(x, y, w, 18 * scale, "#9AA79C", rx=3)  # desk top
        rect(x + 12, y + 18 * scale, 12, 70 * scale, "#8A978C")
        rect(x + w - 24, y + 18 * scale, 12, 70 * scale, "#8A978C")
        for m in range(2):
            mx = x + 30 + m * (w / 2)
            rect(mx, y - 78 * scale, 92 * scale, 60 * scale, INK, rx=3)
            rect(mx + 8, y - 70 * scale, 76 * scale, 8 * scale, "#7F93A8", rx=2)
            rect(mx + 8, y - 56 * scale, 54 * scale, 6 * scale, "#5E7186", rx=2)
            rect(mx + 40 * scale, y - 18 * scale, 12 * scale, 18 * scale, INK2)
        for p in range(3):  # a stack of newspapers
            rect(x + w - 70, y - 8 - p * 7, 52, 7, ["#F2F2EE", "#E6E8E2", "#F7F7F4"][p], stroke="#B9C1B7", sw=1)
person(150, 1080, 0.95)
person(520, 1110, 1.05, color="#46566A")
person(760, 1060, 0.9, color="#556579")

# =====================================================================================================================
# Between them: a pillar
# =====================================================================================================================
rect(895, 70, 130, FLOOR_Y - 70, "#D3DAD1")
rect(880, 70, 160, 26, "#C7CFC5")
rect(880, FLOOR_Y - 26, 160, 26, "#C7CFC5")
for y in range(140, FLOOR_Y - 60, 90):
    line(910, y, 1010, y, "#C2CBC0", 2)

# =====================================================================================================================
# SHOPPING MALL (right)
# =====================================================================================================================
X0 = 1060
rect(X0, 380, W - X0, 22, "#C3CCC1")          # upper floor slab
for x in range(X0 + 10, W, 34):               # balcony railing
    line(x, 330, x, 380, "#B3BDB1", 3)
line(X0, 330, W, 330, "#A9B4A7", 5)

def shop(x, y, w, h, awning, goods):
    rect(x, y, w, h, "#F3F6F2", stroke="#BCC6BA", sw=2)
    stripes = 8
    for s in range(stripes):  # striped awning
        rect(x - 6 + s * (w + 12) / stripes, y - 28, (w + 12) / stripes + 1, 28,
             awning if s % 2 == 0 else "#FFFFFF")
    rect(x - 6, y - 28, w + 12, 28, "none", stroke="#BCC6BA", sw=1.5)
    rect(x + 12, y + 14, w - 24, h - 26, GLASS, stroke=GLASS_D, sw=2)
    if goods == "shelves":
        for r in range(3):
            line(x + 18, y + 50 + r * 34, x + w - 18, y + 50 + r * 34, "#B3C2BA", 3)
            for b in range(5):
                rect(x + 26 + b * (w - 52) / 5, y + 28 + r * 34, 16, 20,
                     random.choice([GREEN_XL, WARM_L, "#B9C6D4", "#D8D2A8"]), rx=2)
    elif goods == "mannequins":
        for b in range(3):
            mx = x + 40 + b * (w - 80) / 2
            add(f'<circle cx="{mx:.0f}" cy="{y + 40}" r="10" fill="#B7C3BB"/>')
            rect(mx - 14, y + 52, 28, 52, random.choice([GREEN_L, WARM_L, "#9FB0C2"]), rx=8)
    else:  # phones and screens
        for b in range(4):
            rect(x + 26 + b * (w - 52) / 4, y + 40, 22, 40, INK2, rx=4)
            rect(x + 29 + b * (w - 52) / 4, y + 45, 16, 28, "#8FA3B8", rx=2)

upper = [(1090, 170, 230, 150, GREEN, "shelves"), (1360, 170, 240, 150, WARM_L, "mannequins"),
         (1640, 170, 240, 150, GREEN_L, "screens")]
lower = [(1090, 560, 250, 230, GREEN_L, "mannequins"), (1600, 560, 280, 230, GREEN, "shelves")]
for args in upper + lower:
    shop(*args)

# escalator from the lower floor up to the balcony
add(f'<path d="M1370 {FLOOR_Y} L1580 400 L1620 400 L1410 {FLOOR_Y} Z" fill="#AEB9AC"/>')
for k in range(14):
    t = k / 14
    line(1370 + 210 * t, FLOOR_Y - 460 * t, 1410 + 210 * t, FLOOR_Y - 460 * t, "#C9D1C7", 3)
line(1360, FLOOR_Y - 40, 1572, 360, "#8D998B", 7)
line(1420, FLOOR_Y - 40, 1632, 360, "#8D998B", 7)

for (x, label, color) in ((1180, "SALE", WARM), (1470, "50% OFF", GREEN), (1760, "NEW", WARM)):  # hanging banners
    line(x, 70, x, 104, "#A9B4A7", 2)
    line(x + 120, 70, x + 120, 104, "#A9B4A7", 2)
    rect(x - 10, 104, 140, 46, color, rx=3)
    text(x + 60, 136, label, 26, "#FFFFFF", anchor="middle")

for px in (1065, 1895):  # potted plants
    rect(px - 22, FLOOR_Y - 40, 44, 40, "#A68F78", rx=4)
    for a in (-30, -10, 10, 30):
        add(f'<ellipse cx="{px + a * 0.6:.0f}" cy="{FLOOR_Y - 70}" rx="14" ry="34" fill="{GREEN_L}" '
            f'transform="rotate({a} {px} {FLOOR_Y - 40})"/>')
person(1250, 1100, 1.0, color="#4A5B6E", bag=WARM)
person(1520, 1070, 0.9, color="#5A6A7C", bag=GREEN)
person(1700, 1120, 1.08, color="#445466", bag="#D8D2A8")
person(1825, 1060, 0.85, color="#5E6E80", bag=WARM_L)

add("</svg>")
path = Path(__file__).resolve().parents[1] / "headlines" / "static" / "headlines" / "backdrop.svg"
path.write_text("\n".join(out), encoding="utf-8")
print(f"wrote {path} ({path.stat().st_size // 1024} KB)")
