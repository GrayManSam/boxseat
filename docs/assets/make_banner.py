"""Draw the README banner: a spectator in a theatre box watching an agent's feed on stage, and the wordmark.

Run from the repository root: python3 docs/assets/make_banner.py [OUT.png]
Needs Pillow. Writes docs/assets/banner.png by default. Same pixel grid as the Firstchair banner (212x42 at 6x).
"""

import sys

from PIL import Image, ImageDraw

W, H, S = 212, 42, 6
OUT = sys.argv[1] if len(sys.argv) > 1 else "docs/assets/banner.png"


def rgb(h, a=255):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c[:3]) + (255,)


BG = rgb("#1b1d2a")
CHALK = (236, 236, 246, 255)
INK = rgb("#12131c")
PURPLE = rgb("#9d7bff")
DEEP = rgb("#5b43b8")
BLUE = rgb("#6ea8ff")
GREEN = rgb("#7fd1a8")
RED = rgb("#ff7a90")
ORANGE = rgb("#ffa65c")
BRASS = rgb("#e0b25a")
LINE = rgb("#3b3f52")
SCREEN = rgb("#11121a")
TEXT = rgb("#8b8fa8")

px: dict[tuple[int, int], tuple] = {}


def put(x, y, c):
    if 0 <= x < W and 0 <= y < H:
        px[(x, y)] = c


def rect(x, y, w, h, c):
    for i in range(w):
        for j in range(h):
            put(x + i, y + j, c)


def disc(cx, cy, r, c):
    for x in range(cx - r, cx + r + 1):
        for y in range(cy - r, cy + r + 1):
            if (x - cx) ** 2 + (y - cy) ** 2 <= r * r + r * 0.6:
                put(x, y, c)


# ---- the theatre box: curtain, valance, parapet with a brass rail
for x in range(4, 11):  # left drape with folds
    for y in range(3, 37):
        put(x, y, shade(DEEP, 0.78 if (x - 4) % 3 == 0 else 1.0))
rect(4, 3, 52, 4, DEEP)
for x in range(4, 56, 4):  # scalloped valance edge
    rect(x, 7, 3, 1, DEEP)
    put(x + 1, 8, DEEP)
rect(4, 2, 52, 1, BRASS)

# spectator: a round blue fellow leaning on the rail, opera glasses up
rect(23, 13, 14, 11, BLUE)
for x, y in ((23, 13), (36, 13), (23, 14), (36, 14)):
    put(x, y, BG)
rect(24, 12, 12, 1, BLUE)
rect(26, 11, 8, 1, BLUE)
rect(23, 21, 14, 3, shade(BLUE, 0.8))  # shoulders in shade
put(29, 16, INK)  # eye that is not behind the glasses
put(30, 16, INK)
put(27, 19, shade(BLUE, 0.6))
rect(28, 20, 3, 1, shade(BLUE, 0.6))  # small smile
# opera glasses
disc(38, 15, 2, BRASS)
disc(43, 15, 2, BRASS)
put(38, 15, INK)
put(43, 15, INK)
rect(40, 15, 1, 1, BRASS)
rect(37, 18, 2, 1, BRASS)  # the handle
rect(36, 19, 3, 2, BLUE)  # the hand holding them

# parapet (the box front) with rail and studs
rect(7, 24, 48, 1, BRASS)
rect(8, 25, 46, 11, PURPLE)
rect(8, 25, 46, 1, shade(PURPLE, 1.15))
rect(8, 34, 46, 2, shade(PURPLE, 0.75))
for x in range(11, 53, 5):
    put(x, 29, BRASS)
    put(x, 30, shade(BRASS, 0.7))
rect(10, 36, 42, 1, shade(PURPLE, 0.55))

# sightline from the glasses to the stage
for x in range(47, 70, 3):
    put(x, 15, shade(PURPLE, 0.75))

# ---- the stage: a terminal showing the feed
X0, Y0, X1, Y1 = 72, 4, 140, 37
rect(X0, Y0, X1 - X0, Y1 - Y0, LINE)
rect(X0 + 1, Y0 + 4, X1 - X0 - 2, Y1 - Y0 - 5, SCREEN)
for i, c in enumerate((RED, ORANGE, GREEN)):
    rect(X0 + 3 + i * 3, Y0 + 1, 2, 2, shade(c, 0.9))
rows = [
    (GREEN, [(10, TEXT), (14, shade(TEXT, 0.8))], 4),
    (GREEN, [(6, TEXT), (20, shade(TEXT, 0.8))], 3),
    (BLUE, [(22, shade(TEXT, 1.2))], 0),  # a note: what the agent said, indented, no mark
    (GREEN, [(8, PURPLE), (16, shade(TEXT, 0.8))], 5),
    (RED, [(8, BLUE), (12, CHALK)], 0),
    (None, [(9, BLUE), (14, CHALK)], -1),  # the running step
]
y = Y0 + 7
for mark, bars, dur in rows:
    x = X0 + 4
    if mark is BLUE:  # note row
        rect(x + 4, y, 1, 2, shade(TEXT, 0.6))
        x += 6
    elif mark is None:
        rect(x, y, 2, 2, PURPLE)
        put(x + 2, y + 1, shade(PURPLE, 0.6))
        x += 4
    else:
        rect(x, y, 2, 2, mark)
        x += 4
    for w, c in bars:
        rect(x, y, w, 2 if c is not CHALK else 2, c)
        x += w + 2
    if dur > 0:
        rect(X1 - 4 - dur, y, dur, 2, shade(TEXT, 0.55))
    if dur == -1:  # the smooth sweep bar on the running row
        rect(X1 - 13, y, 6, 2, PURPLE)
        rect(X1 - 7, y, 1, 2, shade(PURPLE, 0.55))
        rect(X1 - 5, y, 2, 2, CHALK)
    y += 4
# under the failed row: its error line in red
rect(X0 + 8, Y0 + 7 + 4 * 4 + 2, 1, 1, SCREEN)
# stage floor glow
for x in range(X0 - 2, X1 + 2):
    put(x, Y1, shade(PURPLE, 0.35))

# ---- wordmark: chunky lowercase, 2-px stems, rows 0-9 (x-height rows 3-9)
G = {
    "b": ["##....", "##....", "##....", "#####.", "##..##", "##..##", "##..##", "##..##", "##..##", "#####."],
    "o": ["......", "......", "......", ".####.", "##..##", "##..##", "##..##", "##..##", "##..##", ".####."],
    "x": ["......", "......", "......", "##..##", "##..##", ".####.", "..##..", ".####.", "##..##", "##..##"],
    "s": ["......", "......", "......", ".#####", "##....", "##....", ".####.", "....##", "....##", "#####."],
    "e": ["......", "......", "......", ".####.", "##..##", "##..##", "######", "##....", "##....", ".#####"],
    "a": ["......", "......", "......", ".####.", "....##", ".#####", "##..##", "##..##", "##..##", ".#####"],
    "t": [".....", ".##..", ".##..", "#####", ".##..", ".##..", ".##..", ".##..", ".##..", "..###"],
}
WORD = "boxseat"
gap = 1
width = sum(max(len(r) for r in G[ch]) for ch in WORD) + gap * (len(WORD) - 1)
WX = 146 + (W - 146 - 4 - width) // 2
WY = 14
shadow = set()
x = WX
for ch in WORD:
    for j, row in enumerate(G[ch]):
        for i, c in enumerate(row):
            if c == "#":
                put(x + i, WY + j, CHALK)
                shadow.add((x + i + 1, WY + j + 1))
    x += max(len(r) for r in G[ch]) + gap
for p in shadow:
    if p not in px:
        px[p] = (48, 44, 70, 255)
box_w = sum(max(len(r) for r in G[c]) for c in "box") + gap * 2
rect(WX, WY + 12, box_w, 1, PURPLE)

# ---- render
img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
mask = Image.new("L", img.size, 0)
ImageDraw.Draw(mask).rounded_rectangle([0, 0, W * S - 1, H * S - 1], radius=30, fill=255)
base = Image.new("RGBA", img.size, BG)


def cells(layer, test, color):
    d = ImageDraw.Draw(layer)
    for gy in range(H):
        for gx in range(W):
            if test(gx, gy):
                d.rectangle([gx * S, gy * S, gx * S + S - 1, gy * S + S - 1], fill=color)


# a soft stepped glow from the stage screen
for r, al in ((44, 8), (38, 10), (33, 12)):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    cells(layer, lambda gx, gy, r=r: ((gx - 106) / r) ** 2 + ((gy - 20) / (r * 0.55)) ** 2 <= 1, (157, 123, 255, al))
    base = Image.alpha_composite(base, layer)

d = ImageDraw.Draw(base)
for (gx, gy), c in px.items():
    d.rectangle([gx * S, gy * S, gx * S + S - 1, gy * S + S - 1], fill=c)
img.paste(base, (0, 0), mask)
img.save(OUT)
print(OUT, img.size)
