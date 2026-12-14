"""Codex: reads ~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from ..describe import describe_codex
from ..model import Action, Note, Session
from . import Tail, parse_ts

NAME = "Codex"
_EXIT = re.compile(r"(?:exit(?:ed)?(?: with)? code:?\s*|\"exit_code\":\s*)(-?\d+)", re.I)


def _texts(content: object, kinds: tuple[str, ...]) -> str:
    if not isinstance(content, list):
        return ""
    return " ".join(str(c.get("text", "")) for c in content if isinstance(c, dict) and c.get("type") in kinds)


def _output_text(out: object) -> str:
    if isinstance(out, str):
        try:
            j = json.loads(out)
            if isinstance(j, dict):
                return json.dumps(j)
        except ValueError:
            pass
        return out
    if isinstance(out, list):
        return _texts(out, ("input_text", "output_text", "text"))
    if isinstance(out, dict):
        return json.dumps(out)
    return ""


class CodexSource:
    name = NAME

    def __init__(self, root: Path | None = None, since: float = 3 * 3600) -> None:
        self.root = root or Path.home() / ".codex" / "sessions"
        self.since = since
        self.tails: dict[Path, Tail] = {}
        self._scan_at = 0.0
        self._files: list[Path] = []

    def discover(self, now: float | None = None) -> list[Path]:
        now = now or time.time()
        if not self.root.is_dir():
            return []
        if now - self._scan_at > 5 or not self._files:  # the tree is deep; rescan every few seconds
            self._scan_at = now
            files = []
            for f in self.root.glob("*/*/*/rollout-*.jsonl"):
                try:
                    if now - f.stat().st_mtime <= self.since:
                        files.append(f)
                except OSError:
                    pass
            self._files = files
        return self._files

    def poll(self, sessions: dict[str, Session], now: float | None = None) -> bool:
        changed = False
        for f in self.discover(now):
            if f not in self.tails:
                self.tails[f] = Tail(f)
            key = "codex:" + f.stem
            for rec in self.tails[f].read():
                s = sessions.get(key)
                if s is None:
                    s = sessions[key] = Session(key=key, source=NAME, project="codex")
                changed |= apply_record(s, rec)
        return changed


def apply_record(s: Session, rec: dict) -> bool:
    typ = rec.get("type")
    p = rec.get("payload") or {}
    at = parse_ts(rec.get("timestamp"), time.time())
    if typ in ("session_meta", "turn_context"):
        cwd = p.get("cwd")
        if cwd:
            s.project = Path(cwd).name or s.project
        return False
    if typ != "response_item":
        return False
    pt = p.get("type")
    if pt in ("function_call", "custom_tool_call"):
        cid = str(p.get("call_id") or p.get("id"))
        if cid in s.by_id:
            return False
        d = describe_codex(str(p.get("name", "")), p.get("arguments") if pt == "function_call" else p.get("input"))
        if d is None:
            return False
        k, title, detail = d
        s.add(Action(id=cid, kind=k, title=title, detail=detail, started=at))
        return True
    if pt in ("function_call_output", "custom_tool_call_output"):
        cid = str(p.get("call_id", ""))
        if cid not in s.by_id:
            return False
        text = _output_text(p.get("output"))
        m = _EXIT.search(text)
        failed = bool(m and m.group(1) != "0")
        s.finish(cid, at, failed, error=(f"exit code {m.group(1)}" if failed and m else ""))
        return True
    if pt == "message":
        role = p.get("role")
        if role == "assistant":
            text = _texts(p.get("content"), ("output_text",)).strip()
            if text:
                s.add(Note(text=" ".join(text.split()), at=at, who="agent"))
                return True
        elif role == "user":
            text = _texts(p.get("content"), ("input_text",)).strip()
            if text and not text.startswith(("<", "#")):
                s.add(Note(text=" ".join(text.split()), at=at, who="you"))
                return True
    return False
