"""Draw docs/assets/console.svg: one real Boxseat frame of the built-in demo session (made-up data).

Run from the repository root: python3 docs/assets/make_console.py [OUT.svg]
Every cell is placed on a fixed grid, so the picture lines up whatever font GitHub falls back to.
Nerd Font icons are left out (GitHub has no Nerd Font); the words beside them stay.
"""

import re
import sys
import time
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from boxseat.demo import DemoSource  # noqa: E402
from boxseat.render import View, cell_width, frame  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else "docs/assets/console.svg"
COLS, ROWS = 100, 25
CW, LH, PAD, TOP = 8.4, 19, 18, 34
SGR = re.compile(r"\x1b\[([0-9;]*)m")

start = time.mktime((2026, 1, 15, 10, 0, 0, 0, 0, -1))
now = start + 26.4
sessions: dict = {}
DemoSource(start=start).poll(sessions, now)
for s in sessions.values():
    for it in s.items:
        it.seen_at = 1.0  # settled: no fade
rows, _ = frame(sessions, View(), COLS, ROWS, now)
rows[0] = rows[0].replace(time.strftime("%H:%M"), "10:00")


def cells(row):
    """Yield (col, char, rgb, bold, italic) for every visible cell of an ANSI row."""
    col, rgb, bold, ital = 0, None, False, False
    pos = 0
    for m in list(SGR.finditer(row)) + [None]:
        text = row[pos: m.start()] if m else row[pos:]
        for ch in text:
            if 0xF0000 <= ord(ch) <= 0xFFFFD or 0xE000 <= ord(ch) <= 0xF8FF:
                ch = " "  # Nerd Font icon
            yield col, ch, rgb, bold, ital
            col += max(1, cell_width(ch))
        if not m:
            break
        pos = m.end()
        codes = [c for c in m.group(1).split(";") if c] or ["0"]
        i = 0
        while i < len(codes):
            c = codes[i]
            if c == "0":
                rgb, bold, ital = None, False, False
            elif c == "1":
                bold = True
            elif c == "3":
                ital = True
            elif c == "38" and i + 4 < len(codes) and codes[i + 1] == "2":
                rgb = tuple(int(x) for x in codes[i + 2: i + 5])
                i += 4
            i += 1


width = PAD * 2 + COLS * CW
height = TOP + ROWS * LH + PAD
out = [
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}" '
    'role="img" aria-label="Boxseat showing a made-up Claude Code session: a request, the agent\'s notes, searches, reads, '
    'edits, tests, browser steps, a failed type check and a running step">',
    f'<rect width="100%" height="100%" rx="12" fill="#1b1d2a"/>',
    '<circle cx="22" cy="17" r="5" fill="#ff7a90"/><circle cx="40" cy="17" r="5" fill="#ffa65c"/><circle cx="58" cy="17" r="5" fill="#7fd1a8"/>',
    '<text x="50%" y="21" text-anchor="middle" font-family="ui-monospace,SFMono-Regular,Menlo,Consolas,monospace" '
    'font-size="12" fill="#8b8fa8">boxseat --demo</text>',
    '<g font-family="ui-monospace,SFMono-Regular,\'JetBrains Mono\',Menlo,Consolas,\'DejaVu Sans Mono\',monospace" font-size="14" xml:space="preserve">',
]
for r, row in enumerate(rows):
    y = TOP + r * LH + 14
    run, run_col, run_style = "", 0, None
    pieces = []
    for col, ch, rgb, bold, ital in cells(row):
        style = (rgb, bold, ital)
        # ASCII letters share a run; every other symbol gets its own exact position.
        if style != run_style or not (ch.isascii() and run.isascii()) or ch == " " and run.endswith("  "):
            if run.strip():
                pieces.append((run_col, run, run_style))
            run, run_col, run_style = ch, col, style
        else:
            run += ch
    if run.strip():
        pieces.append((run_col, run, run_style))
    for col, text, (rgb, bold, ital) in pieces:
        lead = len(text) - len(text.lstrip(" "))
        text = text.strip(" ")
        fill = "#%02x%02x%02x" % rgb if rgb else "#c9cbe0"
        attrs = f'x="{PAD + (col + lead) * CW:.1f}" y="{y}" fill="{fill}"'
        if bold:
            attrs += ' font-weight="700"'
        if ital:
            attrs += ' font-style="italic"'
        if not text.isascii():
            attrs += f' textLength="{len(text) * CW:.1f}" lengthAdjust="spacingAndGlyphs"' if len(text) > 3 else ""
        out.append(f"<text {attrs}>{escape(text)}</text>")
out.append("</g></svg>")
Path(OUT).write_text("\n".join(out) + "\n")
print(OUT, f"{width:.0f}x{height:.0f}")
