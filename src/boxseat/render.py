"""Builds one frame of the screen as a list of strings, one per terminal row.

Pure functions only: no terminal access here, so frames can be tested and snapshotted.
"""
from __future__ import annotations

import math
import time
import unicodedata
from dataclasses import dataclass, field

from .model import Action, Item, Kind, Note, Session, Status
from .redact import Redactor

# ── Colours (truecolor). Calm defaults: soft text, purple and blue accents, orange only when you are needed.
PALETTE = {
    "fg": (201, 203, 224), "bright": (228, 228, 239), "dim": (139, 143, 168), "faint": (96, 100, 124),
    "line": (59, 63, 82), "purple": (157, 123, 255), "blue": (110, 168, 255), "green": (127, 209, 168),
    "red": (255, 122, 144), "orange": (255, 166, 92), "bg": (27, 29, 42),
}

ICONS = {
    Kind.RUN: "󰆍", Kind.READ: "󰈙", Kind.EDIT: "󰏫", Kind.SEARCH: "󰍉", Kind.WEB: "󰖟", Kind.BROWSER: "󰇧",
    Kind.HELPER: "󰚩", Kind.ASK: "󰋗", Kind.PLAN: "󰄲", Kind.TOOL: "󰒓",
}
WORDS = {
    Kind.RUN: "run", Kind.READ: "read", Kind.EDIT: "edit", Kind.SEARCH: "search", Kind.WEB: "web",
    Kind.BROWSER: "browser", Kind.HELPER: "helper", Kind.ASK: "needs you", Kind.PLAN: "plan", Kind.TOOL: "tool",
}
KIND_COLOUR = {
    Kind.RUN: "blue", Kind.READ: "dim", Kind.EDIT: "purple", Kind.SEARCH: "dim", Kind.WEB: "blue",
    Kind.BROWSER: "blue", Kind.HELPER: "purple", Kind.ASK: "orange", Kind.PLAN: "dim", Kind.TOOL: "dim",
}
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
EIGHTHS = " ▏▎▍▌▋▊▉█"
FADE_S = 0.35


@dataclass
class View:
    """What the person has chosen to look at."""
    session_key: str | None = None  # None = follow the busiest recent session
    scroll: int = 0  # rows scrolled up from the newest
    details: bool = False  # show the command line under every action, not only running and failed ones
    help: bool = False
    colour: bool = True
    ascii: bool = False
    calm: bool = False  # no motion: no fades, no sweeps, a still marker for running work
    redact: Redactor = field(default_factory=Redactor)
    cache: dict = field(default_factory=dict, repr=False)  # rendered rows of settled items


# ── Text width helpers (East Asian wide = 2 cells, combining = 0) ──────────────────────────────

def cell_width(ch: str) -> int:
    if unicodedata.combining(ch) or ch in "​‍️":
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def text_width(s: str) -> int:
    return sum(cell_width(c) for c in s)


def clip(s: str, width: int, ellipsis: str = "…") -> str:
    if width <= 0:
        return ""
    if text_width(s) <= width:
        return s
    out, used = [], 0
    limit = width - text_width(ellipsis)
    for c in s:
        w = cell_width(c)
        if used + w > limit:
            break
        out.append(c)
        used += w
    return "".join(out) + ellipsis


def _clean(s: str) -> str:
    """Remove control characters so a log line can never move the cursor or change colours."""
    return "".join(c if (c >= " " and c != "\x7f") else " " for c in s)


# ── Colour helpers ─────────────────────────────────────────────────────────────────────────────

def mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = 0.0 if t < 0 else 1.0 if t > 1 else t
    return (round(a[0] + (b[0] - a[0]) * t), round(a[1] + (b[1] - a[1]) * t), round(a[2] + (b[2] - a[2]) * t))


def ease(t: float) -> float:
    t = 0.0 if t < 0 else 1.0 if t > 1 else t
    return t * t * (3 - 2 * t)


class Line:
    """One screen row made of coloured pieces, with an optional right-aligned part."""

    def __init__(self, view: View) -> None:
        self.view = view
        self.left: list[tuple[str, tuple[int, int, int] | None, str]] = []
        self.right: list[tuple[str, tuple[int, int, int] | None, str]] = []

    def add(self, text: str, rgb: tuple[int, int, int] | None = None, attr: str = "") -> "Line":
        self.left.append((_clean(text), rgb, attr))
        return self

    def add_right(self, text: str, rgb: tuple[int, int, int] | None = None, attr: str = "") -> "Line":
        self.right.append((_clean(text), rgb, attr))
        return self

    def _paint(self, parts, width: int) -> tuple[str, int]:
        out, used = [], 0
        for text, rgb, attr in parts:
            room = width - used
            if room <= 0:
                break
            t = clip(text, room)
            used += text_width(t)
            if self.view.colour and (rgb or attr):
                codes = []
                if "b" in attr:
                    codes.append("1")
                if "i" in attr:
                    codes.append("3")
                if rgb:
                    codes.append(f"38;2;{rgb[0]};{rgb[1]};{rgb[2]}")
                out.append(f"\x1b[{';'.join(codes)}m{t}\x1b[0m")
            else:
                out.append(t)
        return "".join(out), used

    def render(self, width: int) -> str:
        rw = sum(text_width(t) for t, _, _ in self.right)
        if rw and rw + 2 > width:
            rw = 0
        right, rw = self._paint(self.right, rw) if rw else ("", 0)
        left, lw = self._paint(self.left, width - rw - (1 if rw else 0))
        gap = width - lw - rw
        return left + (" " * gap if rw else "") + right


# ── Formatting ─────────────────────────────────────────────────────────────────────────────────

def fmt_elapsed(sec: float) -> str:
    sec = max(0, int(sec))
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m {sec % 60:02d}s"
    return f"{sec // 3600}h {(sec % 3600) // 60:02d}m"


def fmt_duration(sec: float) -> str:
    if sec < 10:
        return f"{sec:.1f}s"
    return fmt_elapsed(sec)


def clock(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


def sweep(now: float, cells: int, calm: bool) -> str:
    """A slim bar that fills smoothly left to right using eighth blocks, then starts again."""
    if calm:
        return "·" * cells
    period = 1.6
    t = (now % period) / period
    filled = ease(t) * cells * 8
    full, part = int(filled // 8), int(filled % 8)
    bar = "█" * full + (EIGHTHS[part] if full < cells else "")
    return bar.ljust(cells, " ")[:cells]


# ── Session choice ─────────────────────────────────────────────────────────────────────────────

def ordered(sessions: dict[str, Session]) -> list[Session]:
    return sorted((s for s in sessions.values() if s.items), key=lambda s: s.last_activity, reverse=True)


def current(sessions: dict[str, Session], view: View) -> Session | None:
    if view.session_key and view.session_key in sessions:
        return sessions[view.session_key]
    order = ordered(sessions)
    return order[0] if order else None


# ── Rows for one item ──────────────────────────────────────────────────────────────────────────

def _fade(item: Item, now: float, view: View) -> float:
    if view.calm or not item.seen_at:
        return 1.0
    return ease((now - item.seen_at) / FADE_S)


def item_rows(item: Item, now: float, view: View, last: bool, quiet: bool) -> list[Line]:
    P = PALETTE
    f = _fade(item, now, view)
    faded = lambda name: mix(P["bg"], P[name], 0.25 + 0.75 * f)  # noqa: E731
    r = view.redact
    rows: list[Line] = []
    if isinstance(item, Note):
        ln = Line(view)
        indent = "   ↳ " if item.helper else "  "
        if item.who == "you":
            ln.add(indent).add("you", faded("blue"), "b").add("  › ", faded("dim")).add(r(item.text), faded("bright"))
        elif item.who == "event":
            ln.add(indent).add("◆ ", faded("purple")).add(r(item.text), faded("dim"))
        else:
            ln.add(indent).add("  “", faded("faint")).add(r(item.text), faded("fg"), "i").add("”", faded("faint"))
        ln.add_right(clock(item.at), faded("faint"))
        return [ln]

    a: Action = item
    status = a.status
    if status in (Status.RUNNING, Status.BACKGROUND) and quiet and now - a.started > 600:
        status = Status.STALLED
    ln = Line(view)
    ln.add("   ↳ " if a.helper else "  ")
    if status == Status.RUNNING:
        if view.calm:
            mark, col = "●", P["purple"]
        else:
            mark = SPINNER[int(now * 12) % len(SPINNER)]
            col = mix(P["purple"], P["blue"], 0.5 + 0.5 * math.sin(now * 2 * math.pi / 1.8))
        ln.add(mark, col, "b")
    elif status == Status.BACKGROUND:
        ln.add("◷" if not view.ascii else "~", faded("purple"))
    elif status == Status.DONE:
        ln.add("✓" if not view.ascii else "+", faded("green"))
    elif status == Status.FAILED:
        ln.add("✗" if not view.ascii else "x", faded("red"), "b")
    else:
        ln.add("·", faded("faint"))
    icon = "" if view.ascii else ICONS[a.kind] + " "
    kc = KIND_COLOUR[a.kind]
    ln.add("  " + icon, faded(kc)).add(WORDS[a.kind].ljust(9), faded(kc), "b" if a.kind == Kind.ASK else "")
    title_col = "bright" if status in (Status.RUNNING, Status.FAILED) or a.kind == Kind.ASK else "fg"
    ln.add(r(a.title), faded(title_col), "b" if status == Status.RUNNING else "")

    if status == Status.RUNNING:
        ln.add_right(sweep(now, 8, view.calm), mix(P["line"], P["purple"], 0.7)).add_right("  " + fmt_elapsed(now - a.started), P["bright"])
    elif status == Status.BACKGROUND:
        ln.add_right("in background  " + fmt_elapsed(now - a.started), faded("purple"))
    elif status == Status.FAILED:
        ln.add_right("failed", faded("red"), "b").add_right("  " + clock(a.started), faded("faint"))
    elif status == Status.STALLED:
        ln.add_right("no news", faded("faint"))
    else:
        dur = (a.ended or a.started) - a.started
        ln.add_right(fmt_duration(dur), faded("faint")).add_right("  " + clock(a.started), faded("faint"))
    rows.append(ln)

    show_detail = a.detail and (view.details or status in (Status.RUNNING, Status.FAILED, Status.BACKGROUND) or last)
    pad = "        " + ("   " if a.helper else "") + ("" if view.ascii else "  ")
    if show_detail:
        rows.append(Line(view).add(pad + "  ").add(r(a.detail), faded("faint")))
    if status == Status.FAILED and a.error:
        rows.append(Line(view).add(pad + "  ").add(r(a.error), faded("red")))
    return rows


# ── Whole frame ────────────────────────────────────────────────────────────────────────────────

HELP = [
    ("Boxseat", "watch your AI agents work, one plain line per step"),
    ("", ""),
    ("q", "quit"),
    ("tab", "next session (pins it)"),
    ("a", "back to following the newest session"),
    ("d", "show the command under every step"),
    ("↑ ↓  PgUp PgDn", "scroll back through the feed"),
    ("End", "jump back to the newest step"),
    ("m", "motion on or off (calm mode)"),
    ("?", "this card"),
    ("", ""),
    ("Marks", "⠋ running   ✓ done   ✗ failed   ◷ in background"),
    ("", "orange “needs you” = the agent is waiting on you"),
]


def frame(sessions: dict[str, Session], view: View, width: int, height: int, now: float | None = None) -> tuple[list[str], bool]:
    """Return (rows, animating). animating is True while something on screen moves."""
    now = now if now is not None else time.time()
    P = PALETTE
    s = current(sessions, view)
    order = ordered(sessions)
    rows: list[str] = []
    animating = False

    head = Line(view)
    head.add(" " + ("" if view.ascii else "󰄉 "), P["purple"]).add("Boxseat", P["bright"], "b")
    if s:
        head.add("   " + s.source, P["dim"]).add("  ·  ", P["line"]).add(view.redact(s.project), P["fg"], "b")
        n = s.running
        if n:
            head.add("  ·  ", P["line"]).add(f"{n} running", P["purple"])
    pos = (order.index(s) + 1) if s in order else 0
    mode = "following" if view.session_key is None else "pinned"
    if len(order) > 1:
        head.add_right(f"session {pos}/{len(order)} · {mode}", P["dim"])
    head.add_right(("   " if len(order) > 1 else "") + time.strftime("%H:%M"), P["fg"])
    rows.append(head.render(width))
    rows.append(Line(view).add("─" * width, P["line"]).render(width))

    body_h = max(0, height - 4)
    if view.help:
        body = [Line(view).add("")]
        for k, v in HELP:
            body.append(Line(view).add("   " + k.ljust(18), P["purple"], "b").add(v, P["fg"]))
        lines = [b.render(width) for b in body][:body_h]
    elif s is None:
        msg = [
            Line(view).add(""),
            Line(view).add("   Nothing to watch yet.", P["bright"], "b"),
            Line(view).add("   Start Claude Code, Codex or Copilot in another pane: each step shows up here as it happens.", P["dim"]),
        ]
        lines = [m.render(width) for m in msg][:body_h]
    else:
        quiet = now - s.last_activity > 900
        built: list[str] = []
        need = body_h + view.scroll
        last_action = next((i for i in reversed(s.items) if isinstance(i, Action)), None)
        cache = view.cache
        if cache.get("_sig") != (width, view.details, view.colour, view.ascii, view.calm):
            cache.clear()
            cache["_sig"] = (width, view.details, view.colour, view.ascii, view.calm)
        for item in reversed(s.items):
            if not item.seen_at:
                item.seen_at = now
            fading = not view.calm and now - item.seen_at < FADE_S
            running = isinstance(item, Action) and item.status in (Status.RUNNING, Status.BACKGROUND)
            animating |= fading or (isinstance(item, Action) and item.status == Status.RUNNING and not quiet)
            is_last = item is last_action
            key = (id(item), is_last)
            # Settled rows never change, so they are rendered once and reused on every frame.
            if fading or running or key not in cache:
                ir = [ln.render(width) for ln in item_rows(item, now, view, is_last, quiet)]
                if not (fading or running):
                    cache[key] = ir
            else:
                ir = cache[key]
            built[:0] = ir
            if len(built) >= need:
                break
        view.scroll = max(0, min(view.scroll, max(0, len(built) - body_h)))
        end = len(built) - view.scroll
        lines = built[max(0, end - body_h): end]
        lines = [""] * (body_h - len(lines)) + lines  # newest sits at the bottom, like a terminal
    rows.extend(lines + [""] * (body_h - len(lines)))

    rows.append(Line(view).add("─" * width, P["line"]).render(width))
    foot = Line(view)
    if view.scroll:
        foot.add(" paused  ", P["orange"], "b").add("End", P["bright"], "b").add(" back to live   ", P["dim"])
    for k, v in (("q", "quit"), ("tab", "session"), ("d", "details"), ("↑↓", "scroll"), ("?", "help")):
        foot.add(" " + k, P["bright"], "b").add(" " + v + "  ", P["dim"])
    if view.calm:
        foot.add_right("calm ", P["dim"])
    rows.append(foot.render(width))
    if view.calm:
        animating = False
    return rows[:height], animating
