"""The main loop: read the logs, take keys, draw frames.

Frames are drawn up to --fps times a second (60 by default) only while something on screen moves
(a running step, a line fading in). When nothing moves, Boxseat wakes four times a second to read the
logs and draws only when something changed, so it costs next to nothing when idle.
"""
from __future__ import annotations

import time

from .model import Session
from .render import View, frame, ordered
from .term import Screen

POLL_S = 0.25


def handle_key(key: str, sessions: dict[str, Session], view: View) -> bool:
    """Apply one key. Returns False to quit."""
    if key in ("q", "Q", "\x03"):
        return False
    if key in ("tab", "backtab"):
        order = ordered(sessions)
        if order:
            keys = [s.key for s in order]
            cur = view.session_key if view.session_key in keys else keys[0]
            step = 1 if key == "tab" else -1
            view.session_key = keys[(keys.index(cur) + step) % len(keys)]
            view.scroll = 0
    elif key == "a":
        view.session_key = None
        view.scroll = 0
    elif key == "d":
        view.details = not view.details
    elif key == "m":
        view.calm = not view.calm
    elif key in ("?", "h"):
        view.help = not view.help
    elif key == "\x1b" or (key == "enter" and view.help):
        view.help = False
    elif key == "up":
        view.scroll += 1
    elif key == "down":
        view.scroll = max(0, view.scroll - 1)
    elif key == "pgup":
        view.scroll += 10
    elif key == "pgdn":
        view.scroll = max(0, view.scroll - 10)
    elif key in ("end", "G"):
        view.scroll = 0
    elif key in ("home", "g"):
        view.scroll = 10 ** 6
    return True


def run(sources: list, view: View, fps: float = 60.0, stats: dict | None = None) -> None:
    sessions: dict[str, Session] = {}
    frame_s = 1.0 / max(1.0, fps)
    next_poll = 0.0
    next_frame = 0.0
    with Screen() as scr:
        while True:
            now = time.time()
            if now >= next_poll:
                for src in sources:
                    try:
                        src.poll(sessions, now)
                    except Exception:  # a broken log line must never take the screen down
                        pass
                next_poll = now + POLL_S
            w, h = scr.dims()
            # Building a frame is cheap and Screen.draw writes only changed rows, so draw every wake-up:
            # elapsed counters tick even when no log line arrives.
            rows, animating = frame(sessions, view, w, h, now)
            wrote = scr.draw(rows)
            if stats is not None:
                stats["ticks"] = stats.get("ticks", 0) + 1
                stats["frames"] = stats.get("frames", 0) + (1 if wrote else 0)
            if animating:  # keep a steady beat: aim at the next frame boundary, not "now + one frame"
                if not next_frame or now - next_frame > frame_s:  # first frame, or we fell behind: resync
                    next_frame = now
                next_frame += frame_s
                wait = next_frame - time.time()
            else:
                next_frame = 0.0
                wait = min(next_poll, now + 1.0) - time.time()
            wait = max(0.0, wait)
            for key in scr.keys(wait):
                if not handle_key(key, sessions, view):
                    return
