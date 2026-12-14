"""Turn raw tool calls into short, plain-English lines a person can read at a glance."""
from __future__ import annotations

import json
import shlex
from urllib.parse import urlparse

from .model import Kind

# Tools that are bookkeeping, not work. They are hidden so the feed stays calm.
HIDDEN = {
    "ToolSearch", "TaskOutput", "TaskGet", "TaskList", "ListAgents", "McpTaskCheck",
    "mcp__claude-in-chrome__tabs_context_mcp", "mcp__claude-in-chrome__list_connected_browsers",
}


def _short_path(p: str) -> str:
    p = str(p or "")
    parts = p.rstrip("/").split("/")
    return "/".join(parts[-3:]) if len(parts) > 3 else p


def _host(url: str) -> str:
    try:
        u = urlparse(url)
    except ValueError:
        return url
    path = u.path if u.path not in ("", "/") else ""
    out = (u.netloc or url) + path
    return out if len(out) <= 60 else out[:59] + "…"


def _first_line(s: str, n: int = 200) -> str:
    s = (s or "").strip().splitlines()[0] if (s or "").strip() else ""
    return s if len(s) <= n else s[: n - 1] + "…"


def _browser(name: str, inp: dict) -> tuple[str, str]:
    """name is the tool name with the server prefix removed (navigate, computer, ...)."""
    if name in ("navigate", "browser_navigate"):
        url = inp.get("url", "")
        if url in ("back", "forward"):
            return f"go {url}", ""
        return f"open {_host(url)}", ""
    if name in ("computer",):
        act = inp.get("action", "")
        words = {
            "left_click": "click", "right_click": "right-click", "double_click": "double-click", "triple_click": "select",
            "type": "type text", "key": "press a key", "screenshot": "look at the page", "scroll": "scroll",
            "mouse_move": "move the pointer", "left_click_drag": "drag", "wait": "wait", "zoom": "zoom in to look",
            "hover": "hover", "scroll_to": "scroll",
        }
        what = words.get(act, act.replace("_", " ") or "use the page")
        if act == "key" and inp.get("text"):
            what = f"press {inp['text']}"
        return what, ""
    table = {
        "read_page": "read the page", "get_page_text": "read the page text", "find": "find on the page",
        "form_input": "fill a form field", "javascript_tool": "run a script in the page",
        "tabs_create_mcp": "open a new tab", "tabs_close_mcp": "close a tab", "read_console_messages": "read the console",
        "read_network_requests": "read network requests", "gif_creator": "record a GIF", "resize_window": "resize the window",
        "upload_image": "upload an image", "file_upload": "upload a file", "browser_batch": "do several steps",
        "browser_click": "click", "browser_type": "type text", "browser_snapshot": "look at the page",
        "browser_take_screenshot": "look at the page", "browser_fill_form": "fill a form", "browser_wait_for": "wait",
        "browser_press_key": "press a key", "browser_select_option": "pick an option", "browser_evaluate": "run a script in the page",
    }
    if name == "find" and inp.get("query"):
        return f"find “{_first_line(inp['query'], 40)}” on the page", ""
    return table.get(name, name.replace("_", " ")), ""


def describe_claude(name: str, inp: dict) -> tuple[Kind, str, str] | None:
    """Return (kind, title, detail) for a Claude Code tool call, or None to hide it."""
    inp = inp if isinstance(inp, dict) else {}
    if name in HIDDEN:
        return None
    if name == "Bash":
        cmd = str(inp.get("command", ""))
        title = str(inp.get("description") or "") or _first_line(cmd, 70)
        return Kind.RUN, title, "$ " + _first_line(cmd.replace("\n", " ; "), 400)
    if name == "Read":
        return Kind.READ, f"Read {_short_path(inp.get('file_path', ''))}", ""
    if name in ("Write",):
        return Kind.EDIT, f"Write {_short_path(inp.get('file_path', ''))}", ""
    if name in ("Edit", "MultiEdit"):
        return Kind.EDIT, f"Edit {_short_path(inp.get('file_path', ''))}", ""
    if name == "NotebookEdit":
        return Kind.EDIT, f"Edit notebook {_short_path(inp.get('notebook_path', ''))}", ""
    if name in ("Grep", "Glob"):
        pat = inp.get("pattern", "")
        where = inp.get("path")
        return Kind.SEARCH, f"Search files for “{_first_line(pat, 50)}”" + (f" in {_short_path(where)}" if where else ""), ""
    if name == "WebSearch":
        return Kind.WEB, f"Search the web: {_first_line(inp.get('query', ''), 70)}", ""
    if name == "WebFetch":
        return Kind.WEB, f"Read web page {_host(inp.get('url', ''))}", ""
    if name in ("Agent", "Task"):
        who = inp.get("subagent_type") or "helper"
        return Kind.HELPER, f"Start {who}: {inp.get('description', '')}".rstrip(": "), ""
    if name == "SendMessage":
        return Kind.HELPER, f"Message {inp.get('to', 'another agent')}", _first_line(str(inp.get("message", "")), 160)
    if name == "Workflow":
        return Kind.HELPER, "Run a workflow" + (f": {inp['name']}" if inp.get("name") else ""), ""
    if name == "AskUserQuestion":
        qs = inp.get("questions") or []
        q = qs[0].get("question", "") if qs and isinstance(qs[0], dict) else ""
        return Kind.ASK, "Asking you: " + _first_line(q, 90), ""
    if name in ("TodoWrite", "TaskCreate", "TaskUpdate", "EnterPlanMode", "ExitPlanMode"):
        return Kind.PLAN, {"ExitPlanMode": "Show the plan", "EnterPlanMode": "Start planning"}.get(name, "Update the to-do list"), ""
    if name == "Skill":
        return Kind.PLAN, f"Load skill {inp.get('skill', '')}", ""
    if name == "Monitor":
        return Kind.RUN, f"Watch: {inp.get('description', '')}", ""
    if name == "ScheduleWakeup":
        return Kind.PLAN, f"Wait {int(inp.get('delaySeconds', 0) or 0) // 60} min, then continue", ""
    if name == "TaskStop":
        return Kind.RUN, "Stop a background task", ""
    for prefix in ("mcp__claude-in-chrome__", "mcp__Claude_Browser__", "mcp__playwright__", "mcp__remote-devices__Claude_Browser__"):
        if name.startswith(prefix):
            what, detail = _browser(name[len(prefix):], inp)
            return Kind.BROWSER, "Browser: " + what, detail
    if name.startswith("mcp__"):
        parts = name.split("__")
        server = parts[1] if len(parts) > 1 else "tool"
        tool = parts[-1].replace("_", " ")
        server = server.replace("claude_ai_", "").replace("plugin_", "").replace("_", " ")
        return Kind.TOOL, f"{server}: {tool}", ""
    return Kind.TOOL, name, ""


def describe_codex(name: str, args: object) -> tuple[Kind, str, str] | None:
    """Return (kind, title, detail) for a Codex function or custom tool call."""
    if isinstance(args, str):
        try:
            parsed = json.loads(args)
        except (ValueError, TypeError):
            parsed = args
    else:
        parsed = args
    if name in ("shell", "exec_command", "local_shell", "shell_command", "container.exec"):
        cmd = parsed.get("command") or parsed.get("cmd") if isinstance(parsed, dict) else parsed
        if isinstance(cmd, list):
            if len(cmd) >= 3 and cmd[0] in ("bash", "sh", "zsh") and cmd[1] in ("-lc", "-c"):
                cmd = cmd[2]
            else:
                cmd = shlex.join(str(c) for c in cmd)
        cmd = str(cmd or "")
        return Kind.RUN, _first_line(cmd, 70), "$ " + _first_line(cmd.replace("\n", " ; "), 400)
    if name == "apply_patch":
        text = parsed if isinstance(parsed, str) else json.dumps(parsed)
        files = [ln.split(":", 1)[1].strip() for ln in text.splitlines() if ln.startswith(("*** Update File:", "*** Add File:", "*** Delete File:"))]
        if files:
            more = f" and {len(files) - 1} more" if len(files) > 1 else ""
            return Kind.EDIT, f"Edit {_short_path(files[0])}{more}", ""
        return Kind.EDIT, "Edit files", ""
    if name == "update_plan":
        return Kind.PLAN, "Update the plan", ""
    if name in ("spawn_agent", "send_message", "wait_agent", "list_agents"):
        if name == "spawn_agent":
            label = parsed.get("task_name") or parsed.get("agent") if isinstance(parsed, dict) else ""
            return Kind.HELPER, "Start helper" + (f": {label}" if label else ""), ""
        if name == "send_message":
            return Kind.HELPER, "Message another agent", ""
        return None
    if name in ("web_search", "search"):
        q = parsed.get("query", "") if isinstance(parsed, dict) else ""
        return Kind.WEB, f"Search the web: {_first_line(q, 70)}", ""
    if name in ("view_image",):
        return Kind.READ, "Look at an image", ""
    return Kind.TOOL, name.replace("_", " "), ""
