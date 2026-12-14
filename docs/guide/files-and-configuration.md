[Konvolut](../../README.md) / [Documentation](../README.md) / Files and configuration

# Files and configuration

This page is the reference for the files Konvolut keeps: the card file, a map's `config.json` and its
terminal options, the settings shared by all maps, the environment variables and everything in a map
folder.

## The card file

Every topic's card is a plain text file, `cards/<topic id>.md` in the map folder, which you may edit by
hand:

```
# Garden: beds, soil and watering

## About
Where the beds go and what grows in them.

## Conclusions
- [1] 2026-03-01 · Beds go to the south side.
- [2] 2026-03-04 09:12:40 · The soil is clay: add sand. · archived 2026-03-20 10:00:00 by check: the soil test showed loam
- [3] 2026-03-06 10:15:02 · Carrots need full sun. · checked 2026-03-20 10:02:11 by check: the shaded bed still grows thin ones

## Debts
- [1] open · 2026-03-01 14:05:09 · Buy seeds for carrots.
- [2] done · 2026-03-02 18:30:00 · Measure the beds. · by build: the sizes are in beds.txt
- [3] deferred until 2026-04-01 · 2026-03-03 11:02:57 · Build a greenhouse. · by owner
- [4] open · 2026-03-03 12:00:00 · Fix the tap. · checked 2026-03-20 10:06:30 by check: it still drips
- [5] open · 2026-03-07 09:00:00 · Check the beams. (from a note of topic "Attic")

## Inbox
- [1] 2026-03-05 16:44:21 · new · from kitchen "Kitchen" · Herbs could grow on the kitchen sill.
- [2] 2026-03-06 08:10:00 · read · from attic "Attic" · Check the beams. · debt [5] 2026-03-07 09:00:00 by session
- [3] 2026-03-06 08:20:00 · read · from shed "Shed" · The mower is sold. · noted 2026-03-07 09:01:00 by session: nothing here used it
```

The parts of an item line are separated by a middle dot (the character U+00B7), not by a full stop. A new
card also holds a short comment under its title that explains these line formats.

**Stamps:**

- An item is stamped with the local date and time to the second when it was written; a debt's stamp is
  that of its last status change.
- Items written before the program wrote times carry the date alone and keep it. So do the conclusions
  and debts brought in by `konvolut migrate`: they carry the day of the old conversation (or, for a debt
  without one, the day of the import).

**Numbers:** conclusions, debts and notes each have their own numbers in square brackets, used by the
card commands (see [Card commands for topic sessions](commands.md#card-commands-for-topic-sessions)). A
line without one (added by hand, or written by an older version) gets the next free number the next time
the program writes the card, which it does before it shows that number anywhere.

**Who and why:** a numbered line may end with a tail that says who changed the item last and why:
`by owner` (you, on the page), `by session`, `by check` or `by build`, then, after a colon, the reason in
one line.

- A reason never holds the middle dot (the program writes a comma for it), and the program writes an item
  whose own text ends like a tail with a comma there, so the line reads back the same.
- On a debt the tail is just that, or `checked STAMP by check: ...` when a check kept it (its own stamp
  stays that of its last status change).
- On a conclusion it is `archived STAMP by ...` (sessions no longer receive it) or
  `checked STAMP by check: ...`.
- A note is `new` until its fate is decided and `read` after, and its tail names the fate: `noted`,
  `obsolete` or `debt [N]` (the debt it became), with a stamp of its own. A `read` note without a tail
  counts as noted (an older version's "mark read"). `from` names the sending topic's id and short name.
- You can do the same by hand: add ` · archived by owner` to archive a conclusion, delete the tail to
  restore it.

**Deferred debts:** a deferral's `until` is a date. From that day on the debt counts as open again (the
line itself is not rewritten; see [The card](using-the-map.md#the-card)).

**The About section** is the topic's description: the card's Settings tab shows it, and the topic's session
gets it in its start-up text. Editing it here is the way to change a topic's description.

**Editing by hand:**

- The parser is lenient: `- [ ] text`, `- [x] text`, a debt line without number or status, and dates
  written as DD.MM.YYYY are understood. Such a line is rewritten in the usual form only when the program
  changes that item.
- A tail is read only on a numbered line: a line without a number is read exactly as older versions read
  it, all of its rest being text.
- It never touches lines and sections it does not know. Indented lines under an item are kept as they are.
- Every change re-reads the file under one lock and replaces it in one step, so your edits and the
  sessions' edits do not overwrite each other. If you save the file in an editor while the program is
  changing it, the program applies its change again to what you saved.

## config.json

`config.json` in the map folder holds the map's settings. `konvolut init`, `start` and `migrate apply`
write a new map's `config.json` with its `workdir` and `port`; every other key is optional.

| key | default | meaning |
|---|---|---|
| `workdir` | written as the project folder when the map is created; when missing: your home folder (a map of a project folder needs it) | project folder the topic sessions run in |
| `claude_projects_dir` | `~/.claude/projects` | where Claude Code keeps session files |
| `claude_session_dir` | derived from `workdir` | this project's session folder, if it cannot be derived |
| `port` | 8765; a new map gets a free one | port of the map server (127.0.0.1 only; see [Where a map lives](install.md#where-a-map-lives)) |
| `dwell` | 1.2 | seconds you stay on a topic before its session starts |
| `terminal` | `"embedded"` | `"embedded"` (tmux and ttyd, in the map window) or `"kitty"`; see [Choosing the terminal](terminal.md#choosing-the-terminal) |
| `terminal_port` | `port` + 1 | port of ttyd (127.0.0.1 only) |
| `terminal_options` | see [Terminal options](#terminal-options) | options of the terminal in the window, merged over the defaults |
| `claude`, `tmux`, `ttyd`, `kitty`, `kitten` | found on `PATH` | paths of the programs |

Notes:

- A map found from a project folder whose `workdir` names another folder is not used: every command stops
  and says so (see [Where a map lives](install.md#where-a-map-lives)).
- A `terminal` other than `"embedded"` or `"kitty"`, or `terminal_options` that is not an object, stops
  every command with a message.
- The map server reads the file when it starts: restart the map after a change (`konvolut stop`, then
  `konvolut start`).

## Terminal options

`terminal_options` are ttyd's client options: options of xterm.js (the terminal inside ttyd's page) and a
few of ttyd's own. The defaults are:

```
{"fontSize": 15, "fontFamily": "JetBrains Mono, DejaVu Sans Mono, Menlo, Consolas, monospace",
 "disableLeaveAlert": true, "scrollback": 0}
```

- **No history of its own.** The history of a session is tmux's (the mouse wheel scrolls it), so the
  terminal keeps none of its own and shows no scrollbar.
- **The page's settings go over them.** What is chosen in the page's settings (the theme, the background,
  `fontFamily`, `fontSize`, `lineHeight`) goes over these options; "Reset to defaults" there brings back
  these.
- **A theme of the map's own.** A `theme` here, an object of colours written as `#` and hex digits (at
  least `background` and `foreground`; also `cursor` and the sixteen colours from `black` to
  `brightWhite`), is the map's own colour theme. The terminal uses it while no theme is chosen in the
  settings, and again after "Reset to defaults"; a background chosen in the settings goes over it.

## settings.json

`~/.local/share/konvolut/settings.json` holds the settings chosen in the page, the same for every map:

```
{"terminal": {"theme": "dracula", "background": "#1e1e1e", "fontFamily": "Fira Code", "fontSize": 16, "lineHeight": 1.2}}
```

- Every key is optional.
- `theme` is the id of a theme: `ttyd`, `solarized-dark`, `solarized-light`, `dracula`, `nord` or
  `gruvbox-dark`.
- `background` is a colour as `#rrggbb`; it replaces the background of whichever theme the terminal
  uses.
- `fontSize` is 11 to 24, `lineHeight` 1.0 to 1.6.
- Unknown keys and values out of range are ignored.
- The themes' colours are in `src/konvolut/web/terminal-themes.json`, each with the address it was taken
  from.
- `$KONVOLUT_SETTINGS` names another file to use instead.

## Environment variables

Variables you may set (those that match a key of `config.json` override it):

| variable | meaning |
|---|---|
| `KONVOLUT_HOME` | the map folder to use (see [Where a map lives](install.md#where-a-map-lives)) |
| `KONVOLUT_PORT` | port of the map server, for this run |
| `KONVOLUT_DWELL` | seconds you stay on a topic before its session starts |
| `KONVOLUT_TERMINAL` | `embedded` or `kitty` |
| `KONVOLUT_TERMINAL_PORT` | port of ttyd |
| `KONVOLUT_SOCK` | the kitty remote-control socket |
| `KONVOLUT_SETTINGS` | another file for the settings of the page, instead of `~/.local/share/konvolut/settings.json` |
| `KONVOLUT_KEEP_WORKSPACE=1` | i3: stay on the current workspace |
| `CLAUDE_CONFIG_DIR` | Claude Code's own variable: when set, `konvolut migrate install-skill` copies the skill to `$CLAUDE_CONFIG_DIR/skills` |

Variables Konvolut sets in every topic session: `TOPIC_ID` (the topic's id), `TOPIC_TITLE` (its short
name) and `KONVOLUT_HOME` (the map folder).

Variables `konvolut start` removes before it starts anything: `CLAUDECODE`, `CLAUDE_PID`, `TMUX`,
`TMUX_PANE` and every variable starting with `CLAUDE_CODE_` or `KITTY_`. So the topic sessions do not
inherit them from the terminal or Claude Code session `konvolut start` was run in (Claude Code refuses to
start inside another Claude Code session).

**Test mode:** `KONVOLUT_CMD='printf "%s\n" "$@"; sleep 100000' konvolut start` runs this shell command in
the topic tabs instead of Claude (the would-be claude command line comes as `"$@"`).

## The map folder

A map folder (see [Where a map lives](install.md#where-a-map-lives)) holds:

- **`config.json`**: the map's settings (see [config.json](#configjson)).
- **`state.json`**: the map itself: topics, their places, families and colours, links, session ids.
- **`cards/`**: one card per topic, `<topic id>.md` (see [The card file](#the-card-file)).
- **`history/`** (optional): an earlier conversation of a topic as one file, `<topic id>.md`, which the
  session may search.
- **`deleted/`** (once a topic was deleted): one folder per deleted topic, `<topic id>/`, with its card
  (`card.md`), its earlier conversation (`history.md`, if it had one) and `topic.json`, the topic and its links
  as `state.json` had them (see [Topics](using-the-map.md#topics)).
- **`data/`**:
  - `visits.json`: what you have already seen of each topic (the "new" marks and the reply dot);
  - `past_messages.json` (optional): imported earlier messages for the Conversation tab;
  - `migrations.json` (optional): what each import did.
- **`migrate/`**: work folders of imports.
- **`run/`**: files of the running map:
  - logs: `server.log`, `ttyd.log`, `kitty.log`, `browser.log`, and `hook-errors.log` for hooks that
    failed (see [When something goes wrong](install.md#when-something-goes-wrong));
  - pid files of the map server, ttyd, kitty and the browser;
  - sockets: `tmux.sock` (the map's own tmux server) or `kitty.sock`;
  - `tmux.conf`, the tmux configuration `konvolut start` writes;
  - `terminal.token`, the terminal's access token (readable by you only);
  - `ttyd-index.html`, ttyd's page with Konvolut's script added;
  - `first.session`, the session file of kitty's first tab;
  - the browser profile (`chrome/` or `firefox/`);
  - `write.lock`, the lock every change of a card or of `state.json` takes;
  - `startup/` and `settings/`: the start-up text and the settings file of each topic session (see
    [What Konvolut adds to each Claude Code session](install.md#what-konvolut-adds-to-each-claude-code-session));
  - `claude-mod/`: the Claude Code mod every topic session is started with (the list of topics under `#`
    in its input box, the time above each message); running sessions also write its type declarations
    there;
  - `delivered/`: what each session has already been told, so that it gets only what changed;
  - `refs/`: the topics your latest message to each session refers to (`#id`), which `konvolut read` lets
    that session read until your next message;
  - `activity/`: when each session last got a message from you, when its agent last finished answering,
    when it last asked you something, and when its Claude Code process started.

Next to the map folders, `~/.local/share/konvolut/settings.json` holds the settings all maps share (see
[settings.json](#settingsjson)).
