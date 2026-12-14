"""Command line: `boxseat` (live), `boxseat --demo`, `boxseat --once` (print one frame)."""
from __future__ import annotations

import argparse
import os
import sys
import time

from . import __version__
from .redact import Redactor
from .render import View, frame


def build_sources(args: argparse.Namespace) -> list:
    if args.demo:
        from .demo import DemoSource
        return [DemoSource(start=time.time() - args.demo_at)]
    since = args.since * 60
    out = []
    wanted = {s.strip() for s in args.source.split(",") if s.strip()}
    if "claude" in wanted:
        from .sources.claude import ClaudeSource
        out.append(ClaudeSource(since=since))
    if "codex" in wanted:
        from .sources.codex import CodexSource
        out.append(CodexSource(since=since))
    if "copilot" in wanted:
        from .sources.copilot import CopilotSource
        out.append(CopilotSource(since=since))
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="boxseat", description="Watch your AI coding agents work, one calm line per step.")
    p.add_argument("--source", default="claude,codex,copilot", help="which agents to watch: claude, codex, copilot (default: all)")
    p.add_argument("--since", type=float, default=180, help="show sessions active in the last N minutes (default 180)")
    p.add_argument("--fps", type=float, default=60, help="frames a second while something moves (default 60)")
    p.add_argument("--calm", action="store_true", help="no motion at all: no fades, no sweeps")
    p.add_argument("--details", action="store_true", help="show the command under every step")
    p.add_argument("--private", action="store_true", help="also hide e-mail, IP and MAC addresses (for screen sharing)")
    p.add_argument("--ascii", action="store_true", help="plain symbols, for terminals without a Nerd Font")
    p.add_argument("--no-color", action="store_true", help="no colour (NO_COLOR is honoured too)")
    p.add_argument("--demo", action="store_true", help="play a made-up session, to try Boxseat or take screenshots")
    p.add_argument("--demo-at", type=float, default=0, help=argparse.SUPPRESS)
    p.add_argument("--stats", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--once", action="store_true", help="print one frame and exit")
    p.add_argument("--size", default="", help="WIDTHxHEIGHT for --once (default: the terminal size)")
    p.add_argument("--version", action="version", version=f"boxseat {__version__}")
    args = p.parse_args(argv)

    colour = not (args.no_color or os.environ.get("NO_COLOR"))
    view = View(details=args.details, colour=colour, ascii=args.ascii, calm=args.calm,
                redact=Redactor(private=args.private))
    sources = build_sources(args)

    if args.once:
        sessions: dict = {}
        now = time.time()
        for s in sources:
            s.poll(sessions, now)
        if args.size:
            w, h = (int(x) for x in args.size.lower().split("x"))
        else:
            sz = os.get_terminal_size() if sys.stdout.isatty() else os.terminal_size((100, 30))
            w, h = sz.columns, sz.lines
        for sess in sessions.values():  # a snapshot shows everything settled, without fades
            for it in sess.items:
                it.seen_at = 1.0
        rows, _ = frame(sessions, view, w, h, now)
        sys.stdout.write("\n".join(rows) + "\n")
        return 0

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("boxseat needs a terminal. Use --once to print a single frame.", file=sys.stderr)
        return 2
    from .app import run
    stats: dict = {}
    t0 = time.time()
    try:
        run(sources, view, fps=args.fps, stats=stats)
    except KeyboardInterrupt:
        pass
    if args.stats:
        secs = max(0.001, time.time() - t0)
        print(f"ticks/s {stats.get('ticks', 0) / secs:.1f}  changed frames/s {stats.get('frames', 0) / secs:.1f}", file=sys.stderr)
    return 0
