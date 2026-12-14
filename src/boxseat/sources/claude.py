"""Claude Code: reads ~/.claude/projects/<project>/<session>.jsonl and the sub-agent logs beside it."""
from __future__ import annotations

import re
import time
from pathlib import Path

from ..describe import describe_claude
from ..model import Action, Note, Session, Status
from . import Tail, parse_ts

NAME = "Claude Code"
_NOTIFY = re.compile(r"<task-notification>(.*?)</task-notification>", re.S)


def _tag(body: str, tag: str) -> str:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", body, re.S)
    return m.group(1).strip() if m else ""


def _result_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _human_text(text: str) -> str:
    """The part of a user message a person typed, without the tags the app adds."""
    text = re.sub(r"<system-reminder>.*?</system-reminder>", "", text, flags=re.S)
    text = re.sub(r"<pasted_content[^>]*>.*?</pasted_content[^>]*>", "[pasted text]", text, flags=re.S)
    text = re.sub(r"<command-(?:message|name|args)>(.*?)</command-(?:message|name|args)>", r"\1 ", text, flags=re.S)
    text = re.sub(r"<local-command-[a-z]+>.*?</local-command-[a-z]+>", "", text, flags=re.S)
    return " ".join(text.split())


class ClaudeSource:
    name = NAME

    def __init__(self, root: Path | None = None, since: float = 3 * 3600) -> None:
        self.root = root or Path.home() / ".claude" / "projects"
        self.since = since
        self.tails: dict[Path, Tail] = {}

    def discover(self, now: float | None = None) -> list[Path]:
        now = now or time.time()
        found = []
        if not self.root.is_dir():
            return found
        for proj in self.root.iterdir():
            if not proj.is_dir():
                continue
            for f in list(proj.glob("*.jsonl")) + list(proj.glob("*/subagents/*.jsonl")):
                try:
                    if now - f.stat().st_mtime <= self.since:
                        found.append(f)
                except OSError:
                    pass
        return found

    @staticmethod
    def session_key(path: Path) -> tuple[str, bool]:
        if path.parent.name == "subagents":
            return "claude:" + path.parent.parent.name, True
        return "claude:" + path.stem, False

    def poll(self, sessions: dict[str, Session], now: float | None = None) -> bool:
        changed = False
        for f in self.discover(now):
            if f not in self.tails:
                self.tails[f] = Tail(f)
            key, helper = self.session_key(f)
            for rec in self.tails[f].read():
                s = sessions.get(key)
                if s is None:
                    s = sessions[key] = Session(key=key, source=NAME, project=_project(f, rec))
                if not helper and rec.get("cwd"):
                    s.project = Path(rec["cwd"]).name or s.project
                changed |= apply_record(s, rec, helper or bool(rec.get("isSidechain")))
        return changed


def _project(path: Path, rec: dict) -> str:
    if rec.get("cwd"):
        return Path(rec["cwd"]).name
    proj = path.parent.parent.parent if path.parent.name == "subagents" else path.parent
    return proj.name.rsplit("-", 1)[-1] or proj.name


def apply_record(s: Session, rec: dict, helper: bool = False) -> bool:
    """Apply one log line to a session. Returns True if anything visible changed."""
    kind = rec.get("type")
    if kind not in ("assistant", "user") or rec.get("isMeta") or rec.get("isCompactSummary"):
        return False
    msg = rec.get("message") or {}
    at = parse_ts(rec.get("timestamp"), time.time())
    content = msg.get("content")
    changed = False
    if kind == "assistant" and isinstance(content, list):
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text" and b.get("text", "").strip():
                s.add(Note(text=" ".join(b["text"].split()), at=at, who="agent", helper=helper))
                changed = True
            elif b.get("type") == "tool_use" and b.get("id") not in s.by_id:
                d = describe_claude(str(b.get("name", "")), b.get("input") or {})
                if d is None:
                    continue
                k, title, detail = d
                a = Action(id=str(b.get("id")), kind=k, title=title, detail=detail, started=at, helper=helper)
                if (b.get("input") or {}).get("run_in_background"):
                    a.detail = (a.detail + "  (in the background)").strip()
                s.add(a)
                changed = True
        return changed
    if kind == "user":
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        if not isinstance(content, list):
            return False
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_result":
                tid = str(b.get("tool_use_id", ""))
                a = s.by_id.get(tid)
                if a is None:
                    continue
                text = _result_text(b.get("content"))
                failed = bool(b.get("is_error"))
                background = "(in the background)" in a.detail or "running in background with ID" in text
                err = text.strip().splitlines()[0][:200] if failed and text.strip() else ""
                s.finish(tid, at, failed, err, background=background)
                changed = True
            elif b.get("type") == "text":
                text = b.get("text", "")
                for body in _NOTIFY.findall(text):
                    tid, status, summary = _tag(body, "tool-use-id"), _tag(body, "status"), _tag(body, "summary")
                    a = s.by_id.get(tid)
                    if a is not None and a.status in (Status.BACKGROUND, Status.RUNNING):
                        s.finish(tid, at, failed=status not in ("completed", "success", "done"), error=summary)
                    if summary:
                        s.add(Note(text=summary, at=at, who="event", helper=helper))
                    changed = True
                if _NOTIFY.search(text) or helper:
                    continue
                human = _human_text(text)
                if human and not human.startswith("<") and not human.startswith("[Request interrupted"):
                    s.add(Note(text=human, at=at, who="you"))
                    changed = True
    return changed
