[Konvolut](../../README.md) / [Documentation](../README.md) / Installing and running

# Installing and running

This page covers what Konvolut needs, how to install, start, stop, update and remove it, where it keeps
its maps, what it relies on in Claude Code, and what to do when something does not work.

## Requirements

- **Linux**, with **Python 3.10 or newer**. Konvolut uses the standard library only: there is nothing
  to install with pip.
  - macOS: not tested. A few macOS variants are there (where Chrome is, `open`, `lsof`), but nobody has
    run it there yet.
  - Windows is not supported: Konvolut uses parts of Python that exist only on Unix-like systems, and
    tmux.
- **[tmux](https://github.com/tmux/tmux) 3.2 or newer and [ttyd](https://github.com/tsl0922/ttyd)** for
  the terminal in the map window (the default). tmux keeps the topic sessions running; ttyd shows a
  terminal inside a web page. Install them with `sudo apt install tmux ttyd`, or `brew install tmux ttyd`,
  or take a ttyd binary from its [releases page](https://github.com/tsl0922/ttyd/releases).
  `konvolut start` says which of the two is missing.
- **A clipboard program** for copying text out of the terminal in the map window: `xclip` or `xsel` with
  X11, `wl-copy` (from the wl-clipboard package) with Wayland, for example `sudo apt install xclip`; macOS
  has `pbcopy` already. Without one, text you select with the mouse is not copied, and `konvolut start`
  does not warn about it (see [Selecting and copying](terminal.md#selecting-and-copying) for the way
  round it).
- **A browser.** Konvolut opens Google Chrome as an app window with a profile of its own; without Chrome,
  Firefox (also with a profile of its own); otherwise the system's default browser. If none is found,
  open the address `konvolut start` prints yourself.
- **[Claude Code](https://docs.claude.com/en/docs/claude-code)**: the `claude` command.
- **Only for the kitty terminal** (see [Choosing the terminal](terminal.md#choosing-the-terminal)):
  [kitty](https://sw.kovidgoyal.net/kitty/), which Konvolut drives through its remote control, and
  optionally the i3 window manager (the terminal and the map then open side by side on a free workspace).

**Use the terminal in the map window only on a computer that only you use.** Any other program or user
on the same computer can ask the map for the terminal's access token and open a terminal that runs
commands as you. On a shared computer, choose the kitty terminal instead. The details are in
[Access protection](terminal.md#access-protection).

## Install

```
git clone https://github.com/makseq/konvolut.git && cd konvolut
bin/konvolut install                        # the konvolut command in any folder
# if konvolut is not found next: install has printed a line to add to your shell profile
cd /path/to/your/project && konvolut start  # topic sessions run in this folder
```

What `konvolut install` does:

- It puts a symbolic link `~/.local/bin/konvolut` to the checkout's `bin/konvolut`. The command then
  works in any folder, and a `git pull` in the checkout updates it. Topic sessions and their hooks call
  the checkout's own path, as they do without installing.
- Run again, it says that the command is already installed.
- When `~/.local/bin/konvolut` is anything else (a file, or a link to another checkout), it names it and
  changes nothing.
- When `~/.local/bin` is not on your `PATH` (usual on macOS), it prints the line to add to your shell
  profile (`~/.bashrc`, `~/.zshrc` or `~/.profile`), `export PATH="$HOME/.local/bin:$PATH"`, and asks you
  to open a new terminal. It never edits profiles itself.

Without installing, call `/path/to/konvolut/bin/konvolut` wherever these pages say `konvolut`. To remove
the command, see [Uninstall](#uninstall).

## Start and stop

- **`konvolut start`** in a project folder opens the map window. The first start there creates the map
  of that folder with one topic (see [Where a map lives](#where-a-map-lives)) and records the folder as
  the map's project folder, where the topic sessions run. What you see then is described in
  [Your first session](using-the-map.md#your-first-session).
- **`konvolut stop`** closes the window, the terminal and the map server, and ends the sessions. They
  continue where they were the next time you open a topic.
- **Closing only the browser window** keeps the sessions running: `konvolut start` opens the window again.
- **`konvolut status`** names the map folder and its project folder and says what is running (see
  [When something goes wrong](#when-something-goes-wrong)).

## Updating

```
konvolut stop                        # in every project folder whose map is running
cd /path/to/konvolut && git pull
konvolut start                       # in each of those folders again
```

Stop the maps before you update, not after. Topic sessions, their hooks and the session commands run the
checkout's code, so a `git pull` reaches them at once, while a running map server and an open map page keep
the code they started with. This matters most when an update changes the lines of the card files, as the
one that numbered conclusions and notes did: an older server reads such lines wrongly, and deciding a note
on its page damages the note's line.

To keep the sessions running instead, end only the map server (`kill $(cat <map folder>/run/server.pid)`),
update, run `konvolut start`, which then starts only the server (it makes the map's default topic current
again), and reload the map page.

What updates when:

- The `konvolut` command is the checkout's own, so it runs the new code at once. So do the hooks of
  sessions that are already running: they call the checkout's path.
- The map page loads its new files the next time the window reloads, but the map server keeps running
  the old code until the map is restarted. The page does not warn about this, so stop and start every
  running map, as above.
- A session keeps the hooks and permissions it was started with until it starts again. `konvolut stop`
  ends the sessions, and they resume when you open their topics.
- Changes to `config.json` take effect when the map is started again: the map server reads the file when
  it starts.

Until a map is restarted after an update, you may see these leftovers of the older version:

- A map server older than the page lists the open sessions by name: the tabs above the terminal then keep
  the order in which the page first saw them, until the map is restarted.
- A map server older than the page has no settings, so the gear in the header is not shown.
- Sessions opened by a version older than the marks on the dots (the turning ring, the "?", the reply dot,
  the number of background tasks) show none of these marks: they get the hooks behind them when they are
  started again.

Sessions seeded by older versions of `konvolut migrate`, with a note in front of every message, are
recognised too: the Conversation tab does not show their copies of the imported messages as new work.

## Uninstall

```
konvolut stop                                # in every project folder whose map is running
rm ~/.local/bin/konvolut                     # the command
rm -rf ~/.local/share/konvolut               # all maps (cards, links, archives) and the shared settings
rm -rf ~/.claude/skills/konvolut-migrate     # only if you ran konvolut migrate install-skill
```

Then delete the checkout itself. Notes:

- The third line deletes every card of every map in `~/.local/share/konvolut`. Copy the `cards/` folders
  of the maps you want to keep first.
- A map kept in a folder of your choice (`--home`) is not in `~/.local/share/konvolut`: delete that folder
  as well.
- When `CLAUDE_CONFIG_DIR` is set, the skill was copied to `$CLAUDE_CONFIG_DIR/skills/konvolut-migrate`
  instead.
- The topic conversations are ordinary Claude Code session files in Claude Code's own folder
  (`~/.claude/projects`). They stay there.
- Konvolut changed nothing in your Claude Code settings, so there is nothing to undo there.

## Where a map lives

Every project folder has a map of its own, kept outside the project, so git, builds and `git clean` never
touch it. Maps are in `~/.local/share/konvolut/`, each in a folder named after the project's path:
`konvolut start` in `/p/myproject` uses `~/.local/share/konvolut/p-myproject`, and every konvolut command
you type in that folder finds this map by itself.

- `konvolut status` names the map folder and its project folder.
- In a project folder that has no map yet, `status` says so, and the commands that work with a map
  (`focus`, `move`, `stop`, the card commands and the others) refuse until `init`, `start` or
  `migrate apply` creates it.

How the folder is chosen:

- **The name** is the absolute path of the project folder with every character other than a Latin letter
  or a digit replaced by `-`, without `-` at the ends: `/work/my.app` has its map in `work-my-app`.
  - Some paths get a shorter name with a hash: a path with any character other than Latin letters,
    digits, `/`, `.`, `_` and `-` (a space, a `+`, a letter of another alphabet), or a name longer than
    40 characters. Such a name is cut to at most 31 characters and ends with `-` and 8 characters of a
    hash of the path, so that it stays unique and short (the map's terminal socket must fit the length
    macOS allows for socket paths). `/p/a+b` has its map in a folder such as `p-a-b-` followed by eight
    hash characters.
  - The root folder `/` has its map in `root`.
- **Only that exact folder counts**: konvolut does not look into parent folders. A command run in
  `/p/myproject/server` uses the map of that subfolder; a map made there by mistake is one folder to
  delete.
- **Two paths with the same name** (`/p/my.app` and `/p/my-app`): a map records its project folder
  (`workdir` in its `config.json`), and a map folder that belongs to another project is never used: the
  command stops and says so. Give the second project a folder of its own with `--home`.
- **`--project PATH`**, before the command, uses the map of that project folder from anywhere, checked in
  the same way: `konvolut --project /p/myproject status`. To choose the map of another project folder,
  use `--project`.
  - `konvolut init --workdir PATH` is the same as `konvolut --project PATH init` only when neither
    `--home` nor `$KONVOLUT_HOME` is set (a topic session sets `$KONVOLUT_HOME`). With either of them,
    the map is the one in that folder, and PATH only becomes its project folder when the map is new.
- **`--home PATH`**, or `$KONVOLUT_HOME`, keeps a map in a folder of your choice; that folder is used as
  it is.
- **Which map a command uses**: `--home`, else `--project`, else `$KONVOLUT_HOME`, else the map of the
  current folder. `--home` and `--project` together are refused. Topic sessions, their hooks and the
  terminal are always given their map's folder (`$KONVOLUT_HOME` or `--home`), so they never depend on
  the folder they run in.
- **Ports.** A new map gets the first port of 8765, 8775, 8785, ... that, together with the next one (the
  port of its terminal), no other map in `~/.local/share/konvolut` uses and nothing listens on at that
  moment.
  - A map uses its `port` (8765 when its `config.json` has none) and its `terminal_port` (`port` + 1 when
    it has none).
  - The port is written into the new map's `config.json`; `$KONVOLUT_PORT` still overrides it for one run.
  - Maps kept elsewhere with `--home` are not seen by this choice: if one clashes, give it another `port`
    in its `config.json`.

What a map folder holds is listed in [The map folder](files-and-configuration.md#the-map-folder).

## What Konvolut relies on

**In short: Konvolut reads Claude Code's own session files, whose format is not documented, so any Claude
Code update may break some of what the map shows until Konvolut is adapted.**

Konvolut reads those files to show what you wrote in a topic's session on its card, to notice that you
stopped an agent with Esc (Claude Code runs no hook for that), to tell when you have answered an agent's
question and how many of its background tasks still run (no hook tells either), to decide whether a
session is resumed or started, and for `konvolut read`. For `konvolut read` it also reads the files of the
helpers (subagents) of a session. `konvolut migrate apply` writes session files for topics that have no
session yet.

When the format changes, until it is adapted:

- the Conversation tab of the card, `konvolut read` and `konvolut migrate extract` may miss messages;
- a seeded session may fail to open (see [Seeded sessions](migrate.md#seeded-sessions));
- a dot's ring may go on turning after you stopped its agent with Esc;
- a "?" may stay on a dot after you answered;
- the number of background tasks may be wrong.

All knowledge of that format is in one file, `src/konvolut/sessions.py`, which is what has to be adapted.
The rest uses documented features of Claude Code only: command line options, hooks (SessionStart,
UserPromptSubmit, Stop, StopFailure, PreToolUse for the AskUserQuestion and ExitPlanMode tools, and
PermissionRequest) and settings, and one Claude Code mod: the list of topics that `#` opens in the input
box (see [Referring to a topic in a message](using-the-map.md#referring-to-a-topic-in-a-message)) and the
time above each message (see [The time of each message](terminal.md#the-time-of-each-message)), for which
the mod reads two fields of each row of the session file (its id and time). Mods are new in Claude Code
(2.1.292) and marked as early access, so an update may change what the list and the times need; references
typed by hand do not depend on it.

The one exception is the card's requests to a session (see
[Working the card](using-the-map.md#working-the-card)): the map types them into the session's terminal only
while it sees Claude Code's input box on that terminal's screen (a box between two rules that starts with
the prompt sign), and it reads from the screen whether you have typed something there. If an update draws
the box differently, the requests wait, with the reason shown on the card, instead of going astray.

### What Konvolut adds to each Claude Code session

Konvolut never changes your own Claude Code settings files. Instead, every topic session is started with
a few additions of its own, for that session only:

- **A settings file** (`run/settings/<topic id>.json` in the map folder), given to Claude Code with
  `--settings`, which adds it to your own settings. It holds the hooks named above, and permissions
  that let the session, without asking you:
  - run the Konvolut commands `conclude`, `debt`, `done`, `drop`, `defer`, `note`, `new` and `read`
    (with the full path of the checkout's `bin/konvolut`);
  - read the map's cards and history files.
- **A start-up text** (`run/startup/<topic id>.md`, given with `--append-system-prompt-file`). It tells
  the session which topic it is about, how the map works and how to use the card commands: record a
  conclusion as soon as a decision is made, add a debt for what is left open, send a note when a finding
  concerns another topic, and, when you start talking about another idea, offer a new topic (never
  create one without your consent). It also asks the session to answer in the language you write in.
- **The map's history folder** as an extra folder the session may read (`--add-dir`).
- **A Claude Code mod** (`run/claude-mod/`, given with `--plugin-dir`, for that session only): the list of
  the map's topics that `#` opens in the input box, and the green date and time above each message. Nothing
  is installed in Claude Code; the folder is a copy of `src/konvolut/claude_mod/` of the checkout, refreshed
  when a session starts.
- **Three environment variables**: `TOPIC_ID` (the topic's id), `TOPIC_TITLE` (its short name) and
  `KONVOLUT_HOME` (the map folder).

A topic whose session already exists is resumed (`claude --resume`); otherwise a new session is started,
named after the topic. `konvolut print-command TOPIC_ID` prints the exact command line of a topic. If
`claude` exits with an error, the terminal keeps its output and adds "The command exited with code N.
Press Enter to close this session."

## When something goes wrong

Start with **`konvolut status`** in the project folder. It shows:

- the map folder and its project folder, and which terminal the map uses;
- whether each process runs (the map server, ttyd or kitty, the browser), with its process id, and for
  the embedded terminal whether the tmux server runs and how many sessions it has;
- the current topic with its id, the topics with an open session, a session that is starting or queued,
  a message the page shows, and whether the map server reaches the terminal;
- or that the map server does not answer at its address.

Then look at the **log files** in the `run/` folder of the map folder:

| file | what writes it |
|---|---|
| `server.log` | the map server |
| `ttyd.log` | ttyd, the terminal in the map window |
| `kitty.log` | kitty, with the kitty terminal |
| `browser.log` | the browser window |
| `hook-errors.log` | the hooks of the topic sessions: a hook never stops a session, it writes its error here |

Messages you may meet, and what they mean:

- **"The terminal in the map window needs tmux and ttyd. Not found: ..."** from `konvolut start`: install
  them (the message gives the commands), or set their paths as `"tmux"` and `"ttyd"` in `config.json`.
- **"The map server did not come up"** or **"The terminal (ttyd) did not come up"**: `konvolut start`
  prints the last lines of the log; the rest is in `server.log` or `ttyd.log`.
- **"Port N of the terminal is in use by another program"**: choose another `terminal_port` in
  `config.json`. When the map server's own port is taken, `server.log` says "Port N is already in use";
  choose another `port`.
- **"The map is running with the other terminal"**: the map still runs with the terminal of the other
  kind. Run `konvolut stop` first.
- **"The command exited with code N. Press Enter to close this session."** in the terminal: Claude Code
  did not start or stopped with an error. `konvolut start` does not check for `claude`; if it is not on
  your `PATH`, give its path as `"claude"` in `config.json`.
- **"map server not responding"** in the header: the page gets no answer from the map server, for
  example after `konvolut stop`. **"terminal not running"**: the map server cannot reach the terminal.
- **"Topic X has no open session. Click its dot to start it."** under the header: the current topic has no
  session yet; clicking its dot starts one.
- **"The terminal runs without konvolut's page script"** from `konvolut start`: see
  [Shift+Enter and the page script](terminal.md#shiftenter-and-the-page-script).
- **"The map folder ... belongs to the project ..., not to ... (their names coincide)"**: give this project
  a map folder of its own with `--home` (see [Where a map lives](#where-a-map-lives)).
- **"There is no map for the project ... yet"**: `konvolut start` creates it.
- **Marks missing on the dots, or a session that seems not to get its card**: look into
  `run/hook-errors.log`.
