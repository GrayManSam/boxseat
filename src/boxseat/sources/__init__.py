"""Sources read an agent's session log files and turn new lines into Boxseat items.

Every source only reads files. Nothing is sent anywhere.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Iterator

BACKFILL_BYTES = 512 * 1024  # how much of an existing log to read when Boxseat starts


def parse_ts(s: object, default: float = 0.0) -> float:
    if not isinstance(s, str) or not s:
        return default
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return default


class Tail:
    """Reads whole JSON lines appended to one file since the last call."""

    def __init__(self, path: Path, backfill: int = BACKFILL_BYTES) -> None:
        self.path = path
        self.buf = b""
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        self.pos = max(0, size - backfill)
        self.skip_partial = self.pos > 0
        self.inode = self._inode()

    def _inode(self) -> int:
        try:
            return os.stat(self.path).st_ino
        except OSError:
            return -1

    def read(self) -> Iterator[dict]:
        try:
            st = self.path.stat()
        except OSError:
            return
        if st.st_ino != self.inode or st.st_size < self.pos:  # replaced or truncated: start again
            self.inode, self.pos, self.buf, self.skip_partial = st.st_ino, 0, b"", False
        if st.st_size == self.pos:
            return
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            chunk = f.read(min(st.st_size - self.pos, 8 * 1024 * 1024))
        self.pos += len(chunk)
        data = self.buf + chunk
        lines = data.split(b"\n")
        self.buf = lines.pop()  # unfinished line, kept for next time
        if self.skip_partial and lines:
            lines.pop(0)
            self.skip_partial = False
        for raw in lines:
            if not raw.strip():
                continue
            try:
                rec = json.loads(raw)
            except ValueError:
                continue
            if isinstance(rec, dict):
                yield rec
