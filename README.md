<p align="center">
  <img src="docs/assets/banner.png" alt="Boxseat: a pixel-art spectator in a purple theatre box looks through opera glasses at a terminal on stage, where an AI agent's steps appear as rows with green, red and purple marks" width="760">
</p>

# Boxseat

**Watch your AI coding agents work, one calm line per step.**

Boxseat is a live view for your terminal. It shows what Claude Code, Codex
and GitHub Copilot are doing as they work: each command they run, each file
they read or edit, each step they take in a browser, and whether it worked.
Steps read as plain words ("Run the unit tests", "Browser: open
localhost:5173") rather than raw logs, so you can follow along at a glance
from the next pane, or from across the room.

It only reads the session logs those tools already write on your machine.
It sends nothing anywhere, needs no API keys and has no dependencies.

![Boxseat showing a made-up session: notes from the agent, searches, reads, edits, tests, browser steps, a failed type check with its error, and a step still running](docs/assets/console.svg)

> Early release (`0.1.0`). Keys and options can still change.

## Contents

- [Install](#install)
- [What you see](#what-you-see)
- [Keys](#keys)
- [In tmux](#in-tmux)
- [Secrets and screen sharing](#secrets-and-screen-sharing)
- [Which agents it watches](#which-agents-it-watches)
- [Smooth, and cheap when idle](#smooth-and-cheap-when-idle)
- [Calm mode and readability](#calm-mode-and-readability)
- [Options](#options)
- [Development](#development)

## Install

Boxseat needs Python 3.10 or newer, on Linux or macOS.

```sh
pipx install git+https://github.com/GrayManSam/boxseat
boxseat            # watch live
boxseat --demo     # try it with a made-up session first
```

`pip install --user git+https://github.com/GrayManSam/boxseat` works too.
Icons look best with a [Nerd Font](https://www.nerdfonts.com/); without one,
run `boxseat --ascii`.

## What you see

One row per step, newest at the bottom, like a terminal:

| Mark | Meaning |
|---|---|
| `⠋` (moving) | running now, with a sweep bar and a timer |
| `✓` | done, with how long it took |
| `✗` | failed, with the first line of the error underneath |
| `◷` | started in the background and still going |
| orange **needs you** | the agent asked you a question and is waiting |

Between the steps, in italics, are the short notes the agent writes as it
goes, and your own requests are marked **you**. When a background job ends,
a ◆ line says so. Sub-agents (helpers) are indented under the session that
started them, in the order things happened.

The command under a step shows only while it runs, when it fails, and for
the latest step. Press `d` to show it under every step.

Boxseat follows the most recently active session on its own. With several
agents working at once, `tab` moves between them and pins the one you pick;
`a` goes back to following.

## Keys

| Key | Does |
|---|---|
| `q` | quit |
| `tab` / `shift-tab` | next / previous session (pins it) |
| `a` | follow the newest session again |
| `d` | show the command under every step |
| `↑` `↓` `PgUp` `PgDn` | scroll back (the feed pauses) |
| `End` | back to live |
| `m` | motion on or off |
| `?` | help |

## In tmux

**Add a tab to the session you already use:**

```sh
contrib/tmux/boxseat-tab            # adds a "Watch" tab, F8 jumps to it
contrib/tmux/boxseat-tab -t work -k F9
```

The tab restarts Boxseat if you close it with `q`, so it never turns into a
dead pane. Running the script again only switches to the tab.

**Or use the whole workspace it came from.** `contrib/tmux/lab/boxseat-lab`
builds a calm tmux workspace in fixed tabs: F5 **Home** (your shell), F6
**Servers** (one pane per SSH host, each reconnecting on its own with
backoff) and F7 **Watch** (Boxseat). Run it again any time: it puts back any
tab or pane that was closed and attaches.

```sh
mkdir -p ~/.config/boxseat-lab
cp contrib/tmux/lab/hosts.example ~/.config/boxseat-lab/hosts   # one ssh alias per line
contrib/tmux/lab/boxseat-lab
```

It is built to be easy to read: icons always come with words, nothing
blinks, the active pane has a thick purple border, inactive panes are dimmed,
and F1 shows a key card. `contrib/tmux/lab/alacritty-lab.toml` sets up a
matching Alacritty window with Atkinson Hyperlegible Mono.

tmux keys belong to the whole tmux server, not to one session. Both scripts
bind their F-keys so they act only in their own session and pass through
everywhere else, but if two scripts bind the same key, the one that ran last
wins.

## Secrets and screen sharing

Everything is masked before it reaches the screen: API keys and tokens
(Anthropic, OpenAI, GitHub, GitLab, Slack, AWS, Google, Stripe, npm), JWTs,
`Authorization` headers, `password=`/`token=`/`secret=` style values,
`--password` style flags, passwords inside URLs, private key blocks and long
random-looking strings. Your home folder shows as `~`.

For a stream or a shared screen, `boxseat --private` also hides e-mail, IP
and MAC addresses.

Masking is best effort: it catches the usual shapes of secrets, not every
possible one. Treat Boxseat like the terminal it sits next to.

## Which agents it watches

| Agent | Log it reads |
|---|---|
| Claude Code | `~/.claude/projects/*/*.jsonl`, plus sub-agent logs |
| Codex | `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl` |
| GitHub Copilot CLI | `~/.copilot/session-state/*/events.jsonl` |

Sessions active in the last three hours show up (`--since` changes that).
Next on the list: Gemini CLI / Antigravity and Grok Build.

These log formats belong to each tool and can change in any release.
Boxseat skips lines it does not understand instead of crashing, so a format
change shows up as missing steps, not a broken screen. Please open an issue
if that happens.

## Smooth, and cheap when idle

Boxseat draws up to 60 frames a second while something on screen moves: the
spinner, the colour pulse on a running step, a new row fading in, and a sweep
bar that fills in eighths of a character cell, so it moves smoothly rather
than in jumps. It does that without a UI framework:

- each frame is built as plain strings, and rows that did not change are
  reused from a cache;
- only the rows that differ from the last frame are sent to the terminal, so a
  typical animated frame is a few hundred bytes;
- every frame goes out inside a synchronized-output block, so the terminal
  never shows half a frame;
- when nothing moves, it stops drawing and only checks the logs four times a
  second.

Building a frame takes under a millisecond. Set `--fps 120` on a
high-refresh screen, or `--fps 30` on a slow machine.

## Calm mode and readability

`m`, or `--calm`, turns off every motion: no fades, no sweep, a steady dot for
running steps. Colours are soft on a dark background, and colour is never the
only signal: every mark has a word or symbol beside it (**done** times,
**failed**, **in background**, **needs you**). `--no-color` (or `NO_COLOR`)
and `--ascii` work anywhere.

## Options

```
boxseat [--source claude,codex,copilot] [--since MINUTES] [--fps N] [--calm]
        [--details] [--private] [--ascii] [--no-color] [--demo] [--once --size WxH]
```

`--once` prints a single frame and exits, which is handy for scripts and
status bars.

## Development

```sh
git clone https://github.com/GrayManSam/boxseat && cd boxseat
python3 -m pytest -q                    # tests
PYTHONPATH=src python3 -m boxseat --demo
python3 docs/assets/make_banner.py      # banner (needs Pillow)
python3 docs/assets/make_console.py     # the console picture, from the demo session
```

The tests use only made-up data. Please keep it that way: no real
transcripts, paths, hostnames or keys in fixtures, issues or screenshots.

A new agent is one file in `src/boxseat/sources/` with a `poll(sessions)`
method that reads its log and adds steps; `describe.py` turns tool calls
into words.

## License

MIT. See [LICENSE](LICENSE).
