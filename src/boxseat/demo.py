"""A made-up session for trying Boxseat and for the README pictures. No real data."""
from __future__ import annotations

import time

from .model import Action, Kind, Note, Session

SCRIPT: list[tuple[float, str, tuple]] = [
    (0.0, "you", ("Add a dark mode toggle to the settings page and make sure the tests pass",)),
    (1.2, "say", ("I'll look at how the settings page is built first.",)),
    (2.0, "act", (Kind.SEARCH, "Search files for “ThemeProvider” in src", "", 0.6)),
    (3.0, "act", (Kind.READ, "Read src/settings/SettingsPage.tsx", "", 0.4)),
    (3.8, "act", (Kind.READ, "Read src/theme/tokens.ts", "", 0.3)),
    (5.0, "say", ("The theme tokens already have a dark set. I'll add a toggle that switches between them.",)),
    (6.2, "act", (Kind.EDIT, "Edit src/settings/SettingsPage.tsx", "", 0.5)),
    (7.0, "act", (Kind.EDIT, "Write src/settings/ThemeToggle.tsx", "", 0.4)),
    (8.0, "act", (Kind.RUN, "Run the unit tests", "$ npm test -- --run settings", 6.5)),
    (15.0, "act", (Kind.RUN, "Start the dev server in the background", "$ npm run dev -- --port 5173", None)),
    (16.0, "act", (Kind.BROWSER, "Browser: open localhost:5173/settings", "", 1.4)),
    (17.6, "act", (Kind.BROWSER, "Browser: click", "", 0.6)),
    (18.4, "act", (Kind.BROWSER, "Browser: look at the page", "", 0.9)),
    (19.6, "say", ("The toggle works. The contrast of the muted text is too low in dark mode, fixing it.",)),
    (20.6, "act", (Kind.EDIT, "Edit src/theme/tokens.ts", "", 0.4)),
    (21.4, "act", (Kind.RUN, "Check types", "$ npx tsc --noEmit", 3.2, True)),
    (25.0, "act", (Kind.EDIT, "Edit src/settings/ThemeToggle.tsx", "", 0.3)),
    (25.6, "act", (Kind.RUN, "Check types", "$ npx tsc --noEmit", 3.0)),
    (29.0, "act", (Kind.ASK, "Asking you: keep the toggle in the header too?", "", None)),
]
LOOP_S = 40.0


class DemoSource:
    name = "demo"

    def __init__(self, start: float | None = None) -> None:
        self.start = start if start is not None else time.time()
        self.done: set[int] = set()
        self.cycle = -1

    def poll(self, sessions: dict[str, Session], now: float | None = None) -> bool:
        now = now if now is not None else time.time()
        cycle, t = divmod(now - self.start, LOOP_S)
        if cycle != self.cycle:
            self.cycle = int(cycle)
            self.done.clear()
            sessions["demo"] = Session(key="demo", source="Claude Code", project="acme-web")
        s = sessions["demo"]
        base = self.start + cycle * LOOP_S
        changed = False
        for i, (at, what, args) in enumerate(SCRIPT):
            if i in self.done or t < at:
                continue
            self.done.add(i)
            changed = True
            if what == "you":
                s.add(Note(text=args[0], at=base + at, who="you"))
            elif what == "say":
                s.add(Note(text=args[0], at=base + at, who="agent"))
            else:
                kind, title, detail, dur = args[:4]
                fail = len(args) > 4 and args[4]
                a = Action(id=f"d{i}", kind=kind, title=title, detail=detail, started=base + at)
                if dur is None and kind == Kind.RUN:
                    a.detail += "  (in the background)"
                s.add(a)
                if dur is not None:
                    a._finish_at = base + at + dur  # type: ignore[attr-defined]
                    a._fail = fail  # type: ignore[attr-defined]
                elif kind == Kind.RUN:
                    s.finish(a.id, base + at, False, background=True)
        for a in s.by_id.values():
            fin = getattr(a, "_finish_at", None)
            if fin is not None and a.ended is None and now >= fin:
                err = "src/settings/ThemeToggle.tsx(14,7): error TS2322: Type 'string' is not assignable to type 'Theme'." if a._fail else ""  # type: ignore[attr-defined]
                s.finish(a.id, fin, bool(a._fail), err)  # type: ignore[attr-defined]
                changed = True
        return changed
