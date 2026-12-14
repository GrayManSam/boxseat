"""GitHub Copilot CLI: reads ~/.copilot/session-state/<session>/events.jsonl."""
from __future__ import annotations

import time
from pathlib import Path

from ..describe import describe_claude
from ..model import Action, Kind, Note, Session
from . import Tail, parse_ts

NAME = "Copilot"

# Copilot's own tool names, mapped onto the Claude Code names describe_claude already knows.
_ALIASES = {
    "bash": "Bash", "view": "Read", "str_replace_editor": "Edit", "edit": "Edit", "create": "Write",
    "grep": "Grep", "glob": "Glob", "web_fetch": "WebFetch", "web_search": "WebSearch", "task": "Agent",
    "read_bash": None, "stop_bash": None, "write_bash": None, "report_intent": None, "think": None,
}


def describe_copilot(name: str, args: dict, title: str = "") -> tuple[Kind, str, str] | None:
    args = args if isinstance(args, dict) else {}
    alias = _ALIASES.get(name, name)
    if alias is None:
        return None
    if alias == "Read" and "path" in args:
        args = {**args, "file_path": args["path"]}
    if alias in ("Edit", "Write") and "path" in args:
        args = {**args, "file_path": args["path"]}
    d = describe_claude(alias, args)
    if d and d[0] == Kind.TOOL and title:  # unknown tool: Copilot's own title reads better than the raw name
        return d[0], title, d[2]
    return d


class CopilotSource:
    name = NAME

    def __init__(self, root: Path | None = None, since: float = 3 * 3600) -> None:
        self.root = root or Path.home() / ".copilot" / "session-state"
        self.since = since
        self.tails: dict[Path, Tail] = {}

    def discover(self, now: float | None = None) -> list[Path]:
        now = now or time.time()
        if not self.root.is_dir():
            return []
        out = []
        for f in self.root.glob("*/events.jsonl"):
            try:
                if now - f.stat().st_mtime <= self.since:
                    out.append(f)
            except OSError:
                pass
        return out

    def poll(self, sessions: dict[str, Session], now: float | None = None) -> bool:
        changed = False
        for f in self.discover(now):
            if f not in self.tails:
                self.tails[f] = Tail(f)
            key = "copilot:" + f.parent.name
            for rec in self.tails[f].read():
                s = sessions.get(key)
                if s is None:
                    s = sessions[key] = Session(key=key, source=NAME, project="copilot")
                changed |= apply_record(s, rec)
        return changed


def apply_record(s: Session, rec: dict) -> bool:
    typ = rec.get("type", "")
    d = rec.get("data") or {}
    at = parse_ts(rec.get("timestamp"), time.time())
    if typ == "session.context_changed" or typ == "session.start":
        cwd = d.get("cwd") or (d.get("context") or {}).get("cwd") if isinstance(d.get("context"), dict) else d.get("cwd")
        if cwd:
            s.project = Path(cwd).name or s.project
        return False
    if typ == "tool.execution_start":
        tid = str(d.get("toolCallId", ""))
        if not tid or tid in s.by_id:
            return False
        desc = describe_copilot(str(d.get("toolName", "")), d.get("arguments") or {}, str(d.get("toolTitle") or ""))
        if desc is None:
            return False
        k, title, detail = desc
        s.add(Action(id=tid, kind=k, title=title, detail=detail, started=at))
        return True
    if typ == "tool.execution_complete":
        tid = str(d.get("toolCallId", ""))
        if tid not in s.by_id:
            return False
        ok = d.get("success", True)
        err = ""
        if not ok:
            res = d.get("result") or d.get("error") or ""
            err = (res.get("content") or res.get("message") or "") if isinstance(res, dict) else str(res)
            err = err.strip().splitlines()[0][:200] if err.strip() else ""
        s.finish(tid, at, not ok, err)
        return True
    if typ == "user.message":
        text = str(d.get("content") or "").strip()
        if text and not text.startswith("<"):
            s.add(Note(text=" ".join(text.split()), at=at, who="you"))
            return True
    if typ == "assistant.message":
        text = str(d.get("content") or "").strip()
        if text:
            s.add(Note(text=" ".join(text.split()), at=at, who="agent"))
            return True
    return False
