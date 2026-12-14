import json
import re
import time
from pathlib import Path

from boxseat.demo import DemoSource
from boxseat.describe import describe_claude, describe_codex
from boxseat.model import Action, Kind, Note, Session, Status
from boxseat.redact import Redactor
from boxseat.render import View, clip, frame, sweep, text_width
from boxseat.sources import Tail
from boxseat.sources import claude as cl
from boxseat.sources import codex as cx
from boxseat.term import Screen

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def visible(s: str) -> str:
    return ANSI.sub("", s)


# ── redaction ─────────────────────────────────────────────────────────────────

# Made-up secrets, assembled at runtime so secret scanners do not flag this test file itself.
AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
JWT = ".".join(["eyJ" + "hbGciOiJIUzI1NiJ9", "eyJ" + "zdWIiOiIxMjM0NTY3ODkwIn0", "dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"])
STRIPE = "sk_" + "live_" + "abcdefghijklmnop1234"


def test_redacts_common_secrets():
    r = Redactor(home="/home/alex")
    samples = [
        "export ANTHROPIC_API_KEY=sk-ant-api03-abcdefghijklmnopqrstuvwxyz",
        "curl -H 'Authorization: " + "Bearer abcdef0123456789abcdef' https://x",
        "git clone https://bob:hunter2secret@github.com/x/y",
        "token ghp_abcdefghijklmnopqrstuvwxyz0123456789",
        "mysql --password=Sup3rS3cret db",
        f"aws {AWS}",
        f"jwt {JWT}",
        "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjE\n-----END OPENSSH PRIVATE KEY-----",
        f"STRIPE {STRIPE}",
    ]
    for s in samples:
        out = r(s)
        for secret in ("abcdefghijklmnopqrstuvwxyz", "hunter2secret", "Sup3rS3cret", AWS,
                       "dozjgNryP4J3", "b3BlbnNzaC1rZXktdjE", STRIPE[:14], "abcdef0123456789abcdef"):
            assert secret not in out, (s, out)
    assert r("/home/alex/code/app") == "~/code/app"


def test_private_mode_hides_addresses_but_default_keeps_them():
    s = "ssh admin@10.0.0.5 # mail bob@example.com mac aa:bb:cc:dd:ee:ff"
    assert "10.0.0.5" in Redactor(home="")(s)
    out = Redactor(private=True, home="")(s)
    assert "10.0.0.5" not in out and "bob@example.com" not in out and "aa:bb:cc:dd:ee:ff" not in out


def test_redaction_leaves_ordinary_commands_alone():
    r = Redactor(home="")
    for s in ("npm test -- --run settings", "git commit -m 'fix tokenizer'", "pytest -k password_reset"):
        assert r(s) == s


# ── describing tool calls ─────────────────────────────────────────────────────

def test_bash_uses_description_as_title():
    k, title, detail = describe_claude("Bash", {"command": "npm test", "description": "Run the unit tests"})
    assert k == Kind.RUN and title == "Run the unit tests" and detail == "$ npm test"


def test_browser_steps_read_like_words():
    assert describe_claude("mcp__claude-in-chrome__navigate", {"url": "https://example.com/a"})[1] == "Browser: open example.com/a"
    assert describe_claude("mcp__claude-in-chrome__computer", {"action": "left_click"})[1] == "Browser: click"
    assert describe_claude("mcp__playwright__browser_snapshot", {})[1] == "Browser: look at the page"


def test_bookkeeping_tools_are_hidden():
    assert describe_claude("ToolSearch", {"query": "x"}) is None


def test_ask_is_flagged():
    k, title, _ = describe_claude("AskUserQuestion", {"questions": [{"question": "Ship it?"}]})
    assert k == Kind.ASK and "Ship it?" in title


def test_codex_shell_and_patch():
    k, title, detail = describe_codex("shell", json.dumps({"command": ["bash", "-lc", "cargo test"]}))
    assert k == Kind.RUN and title == "cargo test" and detail == "$ cargo test"
    k, title, _ = describe_codex("apply_patch", "*** Begin Patch\n*** Update File: src/a.rs\n*** Add File: src/b.rs\n")
    assert k == Kind.EDIT and title == "Edit src/a.rs and 1 more"


# ── Claude Code log parsing ───────────────────────────────────────────────────

def _cc(kind, content, ts="2026-01-01T10:00:00Z", **extra):
    return {"type": kind, "timestamp": ts, "message": {"content": content}, **extra}


def test_claude_records_become_actions_and_notes():
    s = Session(key="k", source="Claude Code", project="p")
    cl.apply_record(s, _cc("user", "please fix the build"))
    cl.apply_record(s, _cc("assistant", [{"type": "text", "text": "On it."},
                                         {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "make", "description": "Build"}}]))
    assert s.by_id["t1"].status == Status.RUNNING
    cl.apply_record(s, _cc("user", [{"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": "Exit code 2\nmake: *** boom"}],
                           ts="2026-01-01T10:00:05Z"))
    a = s.by_id["t1"]
    assert a.status == Status.FAILED and a.error == "Exit code 2" and a.ended - a.started == 5
    notes = [i for i in s.items if isinstance(i, Note)]
    assert [n.who for n in notes] == ["you", "agent"]


def test_claude_skips_reminders_and_meta():
    s = Session(key="k", source="Claude Code", project="p")
    cl.apply_record(s, _cc("user", "<system-reminder>secret context</system-reminder>"))
    cl.apply_record(s, _cc("user", "hello", isMeta=True))
    assert s.items == []


def test_background_task_finishes_on_notification():
    s = Session(key="k", source="Claude Code", project="p")
    cl.apply_record(s, _cc("assistant", [{"type": "tool_use", "id": "bg", "name": "Bash",
                                          "input": {"command": "sleep 60", "description": "Wait", "run_in_background": True}}]))
    cl.apply_record(s, _cc("user", [{"type": "tool_result", "tool_use_id": "bg", "content": "Command running in background with ID: x"}]))
    assert s.by_id["bg"].status == Status.BACKGROUND
    note = ("<task-notification><tool-use-id>bg</tool-use-id><status>completed</status>"
            "<summary>Wait finished</summary></task-notification>")
    cl.apply_record(s, _cc("user", [{"type": "text", "text": note}], ts="2026-01-01T10:01:00Z"))
    assert s.by_id["bg"].status == Status.DONE
    assert any(isinstance(i, Note) and i.who == "event" for i in s.items)


def test_items_stay_in_time_order():
    s = Session(key="k", source="x", project="p")
    s.add(Note(text="later", at=20))
    s.add(Note(text="earlier", at=10))
    assert [i.text for i in s.items] == ["earlier", "later"]


def test_claude_source_reads_files_and_subagents(tmp_path: Path):
    proj = tmp_path / "-home-alex-app"
    (proj / "abc" / "subagents").mkdir(parents=True)
    main = proj / "abc.jsonl"
    sub = proj / "abc" / "subagents" / "agent-1.jsonl"
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    main.write_text(json.dumps(_cc("assistant", [{"type": "tool_use", "id": "m1", "name": "Read", "input": {"file_path": "/x/y.py"}}],
                                   ts=now, cwd="/home/alex/app")) + "\n")
    sub.write_text(json.dumps(_cc("assistant", [{"type": "tool_use", "id": "s1", "name": "Grep", "input": {"pattern": "foo"}}], ts=now)) + "\n")
    src = cl.ClaudeSource(root=tmp_path)
    sessions: dict = {}
    src.poll(sessions)
    s = sessions["claude:abc"]
    assert s.project == "app" and set(s.by_id) == {"m1", "s1"} and s.by_id["s1"].helper
    with main.open("a") as f:  # appended lines are picked up; a half-written line waits
        f.write(json.dumps(_cc("user", [{"type": "tool_result", "tool_use_id": "m1", "content": "ok"}], ts=now)) + "\n{\"type\":")
    src.poll(sessions)
    assert s.by_id["m1"].status == Status.DONE


def test_tail_skips_partial_first_line_when_backfilling(tmp_path: Path):
    f = tmp_path / "log.jsonl"
    f.write_text("".join(json.dumps({"n": i, "pad": "x" * 50}) + "\n" for i in range(100)))
    recs = list(Tail(f, backfill=300).read())
    assert recs and all("n" in r for r in recs) and recs[-1]["n"] == 99


# ── Codex log parsing ─────────────────────────────────────────────────────────

def test_codex_records():
    s = Session(key="c", source="Codex", project="codex")
    cx.apply_record(s, {"type": "turn_context", "payload": {"cwd": "/w/api"}})
    cx.apply_record(s, {"type": "response_item", "timestamp": "2026-01-01T10:00:00Z", "payload": {
        "type": "function_call", "name": "shell", "call_id": "c1", "arguments": json.dumps({"command": ["pytest"]})}})
    cx.apply_record(s, {"type": "response_item", "timestamp": "2026-01-01T10:00:03Z", "payload": {
        "type": "function_call_output", "call_id": "c1", "output": json.dumps({"output": "1 failed", "metadata": {"exit_code": 1}})}})
    assert s.project == "api" and s.by_id["c1"].status == Status.FAILED


# ── rendering ─────────────────────────────────────────────────────────────────

def test_frame_fits_the_terminal_exactly():
    sessions: dict = {}
    DemoSource(start=time.time() - 30).poll(sessions)
    for w, h in ((120, 40), (80, 24), (50, 12), (20, 6)):
        rows, _ = frame(sessions, View(), w, h)
        assert len(rows) == h
        for r in rows:
            assert text_width(visible(r)) <= w, (w, visible(r))


def test_running_work_animates_and_calm_mode_does_not():
    sessions: dict = {}
    now = time.time()
    s = sessions["x"] = Session(key="x", source="Claude Code", project="p")
    s.add(Action(id="a", kind=Kind.RUN, title="Build", started=now - 3))
    _, animating = frame(sessions, View(), 80, 20, now)
    assert animating
    _, animating = frame(sessions, View(calm=True), 80, 20, now)
    assert not animating


def test_secrets_never_reach_the_screen():
    sessions: dict = {}
    s = sessions["x"] = Session(key="x", source="Claude Code", project="p")
    s.add(Action(id="a", kind=Kind.RUN, title="Deploy", detail="$ TOKEN=ghp_abcdefghijklmnopqrstuvwxyz0123 ./deploy", started=time.time()))
    rows, _ = frame(sessions, View(), 120, 10)
    assert "ghp_abcdef" not in "".join(rows)


def test_control_characters_cannot_escape_a_row():
    sessions: dict = {}
    s = sessions["x"] = Session(key="x", source="Claude Code", project="p")
    s.add(Note(text="evil \x1b[2J\x1b]0;title\x07 text", at=time.time()))
    rows, _ = frame(sessions, View(colour=False), 80, 8)
    assert "\x1b" not in "".join(rows)


def test_clip_and_sweep():
    assert clip("hello world", 5) == "hell…"
    assert text_width(clip("日本語のテキスト", 7)) <= 7
    bars = {sweep(t / 60, 8, False) for t in range(96)}
    assert len(bars) > 20  # many distinct sub-cell steps: smooth at 60 fps
    assert all(len(b) == 8 for b in bars)


def test_screen_redraws_only_changed_rows():
    class Out:
        def __init__(self):
            self.data = ""

        def write(self, s):
            self.data += s

        def flush(self):
            pass

    out = Out()
    scr = Screen(out=out)
    scr.resized = False
    scr.prev = ["a", "b", "c"]
    n = scr.draw(["a", "B", "c"])
    assert n > 0 and "\x1b[2;1H" in out.data and "\x1b[1;1H" not in out.data
    assert scr.draw(["a", "B", "c"]) == 0


def test_copilot_events():
    from boxseat.sources import copilot as cp
    s = Session(key="g", source="Copilot", project="copilot")
    cp.apply_record(s, {"type": "session.context_changed", "data": {"cwd": "/w/site"}})
    cp.apply_record(s, {"type": "tool.execution_start", "timestamp": "2026-01-01T10:00:00Z",
                        "data": {"toolCallId": "t1", "toolName": "bash", "arguments": {"command": "npm run build", "description": "Build the site"}}})
    cp.apply_record(s, {"type": "tool.execution_start", "data": {"toolCallId": "t2", "toolName": "read_bash", "arguments": {}}})
    cp.apply_record(s, {"type": "tool.execution_complete", "timestamp": "2026-01-01T10:00:09Z",
                        "data": {"toolCallId": "t1", "success": False, "result": {"content": "Build failed\nmore"}}})
    a = s.by_id["t1"]
    assert s.project == "site" and a.title == "Build the site" and a.status == Status.FAILED and a.error == "Build failed"
    assert "t2" not in s.by_id
