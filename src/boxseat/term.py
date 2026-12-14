"""The terminal side: alternate screen, key input and flicker-free redraws.

Only rows that changed are rewritten, inside a synchronized-output block (DEC mode 2026), so even at
60 frames a second a frame costs a few hundred bytes and the terminal never shows half a frame.
"""
from __future__ import annotations

import os
import select
import shutil
import signal
import sys
import termios
import tty

KEYS = {
    "\x1b[A": "up", "\x1b[B": "down", "\x1b[5~": "pgup", "\x1b[6~": "pgdn",
    "\x1b[F": "end", "\x1b[4~": "end", "\x1bOF": "end", "\x1b[H": "home", "\x1b[1~": "home", "\x1bOH": "home",
    "\t": "tab", "\x1b[Z": "backtab", "\r": "enter", "\n": "enter",
}


class Screen:
    def __init__(self, out=None, inp=None) -> None:
        self.out = out or sys.stdout
        self.inp = inp or sys.stdin
        self.prev: list[str] = []
        self.size = shutil.get_terminal_size((100, 30))
        self.resized = True
        self._saved = None

    def __enter__(self) -> "Screen":
        fd = self.inp.fileno()
        if os.isatty(fd):
            self._saved = termios.tcgetattr(fd)
            tty.setcbreak(fd)
        signal.signal(signal.SIGWINCH, self._on_winch)
        # alternate screen, hide cursor, no line wrap
        self.out.write("\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[2J")
        self.out.flush()
        return self

    def __exit__(self, *exc) -> None:
        self.out.write("\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l")
        self.out.flush()
        if self._saved is not None:
            termios.tcsetattr(self.inp.fileno(), termios.TCSADRAIN, self._saved)

    def _on_winch(self, *_: object) -> None:
        self.resized = True

    def dims(self) -> tuple[int, int]:
        if self.resized:
            self.size = shutil.get_terminal_size((100, 30))
        return self.size.columns, self.size.lines

    def draw(self, rows: list[str]) -> int:
        """Write only the rows that differ from the last frame. Returns bytes written."""
        full = self.resized
        self.resized = False
        parts = ["\x1b[?2026h"]
        if full:
            parts.append("\x1b[0m\x1b[2J")
            self.prev = []
        for i, row in enumerate(rows):
            if full or i >= len(self.prev) or self.prev[i] != row:
                # Clear first, then write: with line wrap off the cursor stays on the last column after a
                # full-width row, so a trailing "erase to end of line" would wipe the last character.
                parts.append(f"\x1b[{i + 1};1H\x1b[0m\x1b[2K{row}\x1b[0m")
        for i in range(len(rows), len(self.prev)):
            parts.append(f"\x1b[{i + 1};1H\x1b[0m\x1b[2K")
        parts.append("\x1b[?2026l")
        self.prev = list(rows)
        if len(parts) == 2:
            return 0
        data = "".join(parts)
        self.out.write(data)
        self.out.flush()
        return len(data)

    def keys(self, timeout: float) -> list[str]:
        """Wait up to timeout seconds for input. Returns key names (or the plain character)."""
        fd = self.inp.fileno()
        try:
            r, _, _ = select.select([fd], [], [], max(0.0, timeout))
        except InterruptedError:  # SIGWINCH
            return []
        if not r:
            return []
        try:
            data = os.read(fd, 1024).decode("utf-8", "ignore")
        except OSError:
            return []
        out, i = [], 0
        while i < len(data):
            for seq in sorted(KEYS, key=len, reverse=True):
                if data.startswith(seq, i):
                    out.append(KEYS[seq])
                    i += len(seq)
                    break
            else:
                ch = data[i]
                i += 1
                if ch == "\x1b":  # an escape sequence we do not use: skip it
                    while i < len(data) and not data[i].isalpha() and data[i] != "~":
                        i += 1
                    i += 1
                    continue
                out.append(ch)
        return out
