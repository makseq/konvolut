# Konvolut

A long working conversation with Claude Code drifts between many ideas. Konvolut splits it
into topics: every topic gets its own Claude Code session and its own card, and all topics sit
as dots on a canvas. The name is borrowed from Walter Benjamin's Arcades Project, where notes
and excerpts are sorted by theme into bundles, each of them a *Konvolut*.

- On the left, a dedicated terminal window: one tab per topic, each running its own session.
- On the right, the canvas: the dots of the topics on top, the card of the current topic below.
- A card holds the topic's **conclusions**, its **debts** (what is left open) and an **inbox**
  of notes from other topics. Sessions write to their card with short commands; you can mark
  debts on the canvas or edit the card file by hand.

## Three link modes

Topics are not isolated: a link from topic A to topic B says how much A sees of B.

| mode | what A's session gets from B |
|---|---|
| sees everything | B's conclusions, B's open debts and the path to B's earlier conversation |
| sees only conclusions | B's conclusions |
| occasionally looks into the data | one line: what B is about and where its card is |

A session gets the fresh card of its topic and what it sees in other topics when it starts (and
after a resume or a compaction). Before each of your messages it gets only what changed since
then: new conclusions and debts in the topics it sees, changed links, new notes. When nothing
changed, nothing is added. Texts are kept under Claude Code's 10 000 character limit for hook
output: long lists show their latest items and point to the card file.

## Requirements

- Linux, Python 3.10 or newer (standard library only, nothing to install)
- [kitty](https://sw.kovidgoyal.net/kitty/) (the terminal; driven through its remote control)
- Google Chrome for the canvas window (Firefox is used if Chrome is missing; otherwise open
  the printed address yourself)
- [Claude Code](https://docs.claude.com/en/docs/claude-code) (the `claude` command)
- optional: the i3 window manager (terminal and canvas then open side by side on a free workspace)

**Honest warning.** To show what you wrote in a topic's own session on the canvas, and to decide
whether a session is resumed or started, Konvolut reads Claude Code's own session files. Their
format is not documented and may change with any Claude Code update; when it does, the
"conversation" panel may show nothing until `src/konvolut/sessions.py` is adapted (all knowledge
of that format is in this one file). The rest uses documented features only: command line
options, hooks and settings.

## Quick start

```
git clone <this repository> konvolut && cd konvolut
cd /path/to/your/project          # topic sessions run here
/path/to/konvolut/bin/konvolut start
```

The first start creates a map with one topic in the home folder (`~/.local/share/konvolut`, or
`--home PATH`, or `$KONVOLUT_HOME`) and records the current folder as the project folder of the
sessions. `konvolut stop` closes the terminal window, the canvas window and the server; the
sessions continue where they were the next time you open a topic.

## Commands

```
konvolut [--home PATH] init [--workdir PATH]   create a map (start does it too)
konvolut start | stop | status                 server, terminal window and canvas window
konvolut move left|right|up|down               go to the neighbouring topic
konvolut focus TOPIC_ID                        make a topic current
konvolut new-form                              open the new-topic form on the canvas
konvolut print-command TOPIC_ID                the claude command a topic tab runs
```

Commands for a topic session; the session calls them itself (the topic comes from `$TOPIC_ID`,
which every tab sets). They change the card files directly, so they work with or without the
server, and each answers with one line:

```
konvolut conclude "text"                       record a conclusion
konvolut debt "text"                           add a debt
konvolut done N | drop N | reopen N            debt N is done | dropped | open again
konvolut defer N YYYY-MM-DD                    defer debt N until that date
konvolut note TOPIC_ID "text"                  send a note to another topic
konvolut new "name" ["first thought"] [--mode all|conclusions|sometimes|none]
```

Keys: on the canvas the arrow keys move between topics, N opens the new-topic form; in the
terminal Ctrl+Alt+arrows and Ctrl+Alt+N do the same. Shortcuts follow the physical keys, so they
also work in a non-Latin keyboard layout.

New sessions start one at a time, in the order you open their topics, and a session starts only
for a topic you stay on: walking past topics with the arrow keys starts nothing.

## Card file

```
# Garden: beds, soil and watering

## About
Where the beds go and what grows in them.

## Conclusions
- 2026-03-01 · Beds go to the south side.

## Debts
- [1] open · 2026-03-01 · Buy seeds for carrots.
- [2] done · 2026-03-02 · Measure the beds.
- [3] deferred until 2026-04-01 · 2026-03-03 · Build a greenhouse.

## Inbox
- 2026-03-05 · new · from kitchen "Kitchen" · Herbs could grow on the kitchen sill.
```

A debt's date is that of its last status change; a note is `new` or `read`. The parser is
lenient (`- [ ] text`, `- [x] text`, a debt line without number or status) and never touches
lines and sections it does not know. Every change re-reads the file under one lock and replaces
it in one step, so your edits and the sessions' edits do not overwrite each other.

## Configuration

`config.json` in the home folder; every key is optional:

| key | default | meaning |
|---|---|---|
| `workdir` | the folder `init`/`start` ran in | project folder the topic sessions run in |
| `claude_projects_dir` | `~/.claude/projects` | where Claude Code keeps session files |
| `claude_session_dir` | derived from `workdir` | this project's session folder, if it cannot be derived |
| `port` | 8765 | port of the map server (127.0.0.1 only) |
| `dwell` | 1.2 | seconds you stay on a topic before its session starts |
| `claude`, `kitty`, `kitten` | found on `PATH` | paths of the programs |

Environment: `KONVOLUT_HOME`, `KONVOLUT_PORT`, `KONVOLUT_DWELL`, `KONVOLUT_SOCK` (kitty socket),
`KONVOLUT_KEEP_WORKSPACE=1` (i3: stay on the current workspace).
Test mode: `KONVOLUT_CMD='printf "%s\n" "$@"; sleep 100000' konvolut start` runs this shell
command in the topic tabs instead of Claude (the would-be claude command line comes as `"$@"`).

## Layout

```
bin/konvolut            the command (runs from a checkout)
src/konvolut/
  config.py             home folder, settings
  storage.py            write lock, atomic replace
  cards.py              card parser, renderer and actions
  state.py, layout.py   the map: topics, links, arrow-key neighbours, free spots for new topics
  sessions.py           Claude Code's session files (the undocumented part)
  history.py            what the conversation panel shows
  context.py            texts for sessions: start-up, session start, per-prompt changes
  claude.py             claude command line, hooks and permissions of a topic session
  commands.py           the session commands
  visits.py             what is "new" since your last visit of a topic
  terminal.py           terminal interface and its kitty implementation
  launcher.py           switching topics, start queue
  server.py             HTTP API and static files
  desktop.py, cli.py    start / stop / status, the command line
  web/                  the canvas page: plain HTML, CSS and JavaScript modules, no build step,
                        nothing loaded from the internet
    index.html, style.css
    js/main.js          entry point: loads the modules, polls the server
    js/api.js           polling the map state and applying it; sending changes
    js/view.js          zoom, pan and the automatic view
    js/canvas.js        topic points, links, arrow-key caps, dragging a point
    js/card.js          the card of the current topic
    js/history.js       the conversation panel
    js/new-topic.js     the new-topic form
    js/keys.js          keyboard (shortcuts follow the physical keys)
    js/header.js, dom.js, dates.js, store.js, constants.js   small shared parts
tests/                  python3 -m pytest   (a few seconds; no Claude, kitty, browser or network)
```

The home folder holds `config.json`, `state.json` (topics, places, links, session ids),
`cards/`, optional `history/` (an earlier conversation of a topic as one file the session may
search), `data/visits.json`, optional `data/past_messages.json` (imported earlier messages for the
conversation panel) and `run/` (logs, pid files, socket, browser profile, session settings).

## License

To be announced. Until then: all rights reserved. You may read the code; any other use, such as
copying, modifying, redistributing or building on it, needs the author's written permission.
To ask, open an issue in this repository.
