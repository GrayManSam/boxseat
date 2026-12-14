"""The things Boxseat shows: actions an agent takes, and short notes in between."""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from enum import Enum


class Status(str, Enum):
    RUNNING = "running"
    BACKGROUND = "background"  # started in the background; finishes later
    DONE = "done"
    FAILED = "failed"
    STALLED = "stalled"  # still open, but the session has gone quiet


class Kind(str, Enum):
    RUN = "run"
    READ = "read"
    EDIT = "edit"
    SEARCH = "search"
    WEB = "web"
    BROWSER = "browser"
    HELPER = "helper"
    ASK = "ask"
    PLAN = "plan"
    TOOL = "tool"


@dataclass
class Action:
    id: str
    kind: Kind
    title: str
    detail: str = ""
    started: float = 0.0
    ended: float | None = None
    status: Status = Status.RUNNING
    error: str = ""
    helper: bool = False  # came from a sub-agent of the session
    seen_at: float = 0.0  # wall-clock time Boxseat first showed it (for the fade-in)


@dataclass
class Note:
    """A line of plain text: what the agent said, what the person asked, or a background event."""
    text: str
    at: float
    who: str = "agent"  # agent | you | event
    helper: bool = False
    seen_at: float = 0.0


Item = Action | Note


@dataclass
class Session:
    key: str  # stable id (source + session id)
    source: str  # "Claude Code" or "Codex"
    project: str
    items: list[Item] = field(default_factory=list)
    by_id: dict[str, Action] = field(default_factory=dict)
    last_activity: float = 0.0

    _times: list[float] = field(default_factory=list, repr=False)

    def add(self, item: Item) -> None:
        """Insert in time order: a session's helpers write to their own logs, read at different moments."""
        at = item.started if isinstance(item, Action) else item.at
        i = bisect.bisect_right(self._times, at)
        self._times.insert(i, at)
        self.items.insert(i, item)
        if isinstance(item, Action):
            self.by_id[item.id] = item
        self.last_activity = max(self.last_activity, at)

    def finish(self, action_id: str, at: float, failed: bool, error: str = "", background: bool = False) -> None:
        a = self.by_id.get(action_id)
        if a is None:
            return
        if background and not failed:
            a.status = Status.BACKGROUND
            return
        a.ended = at
        a.status = Status.FAILED if failed else Status.DONE
        a.error = error
        self.last_activity = max(self.last_activity, at)

    @property
    def running(self) -> int:
        return sum(1 for a in self.by_id.values() if a.status in (Status.RUNNING, Status.BACKGROUND))
