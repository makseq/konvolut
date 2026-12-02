# Konvolut

A long working conversation with Claude Code drifts between many ideas. Konvolut splits it
into topics: every topic gets its own Claude Code session and its own card, and all topics sit
as dots on a canvas. The name is borrowed from Walter Benjamin's Arcades Project, where notes
and excerpts are sorted by theme into bundles, each of them a *Konvolut*.

- On the left, the terminal of the current topic, running its own session. Every topic keeps its
  session; switching topics switches the terminal.
- On the right, the canvas: the dots of the topics on top, the card of the current topic below.
- Both sit in one browser window (the terminal is served by ttyd from tmux). A dedicated kitty
  window with one tab per topic is the alternative (see "Choosing the terminal").
- A card holds the topic's **conclusions**, its **debts** (what is left open) and an **inbox**
  of notes from other topics. Sessions write to their card with short commands; you can close
  debts, archive conclusions and decide what becomes of a note on the canvas, or edit the card
  file by hand. Every item says who changed it last, when and why. With the terminal in the map
  window, buttons on the card also ask the topic's own session to check or implement a debt, to
  check the conclusions and to sort out the inbox (see "Working the card"). The card's tabs:
  Debts (the inbox and the debts side by side), Conclusions, Conversation (the topic's messages)
  and Settings (its links, its colour and its description). The lists of notes, debts and
  conclusions show the newest item first; the Conversation tab reads as a conversation, oldest
  first. The bar between the map and the card is dragged to share the height between them (the
  browser remembers it); "Hide map" at the end of the tabs gives the card the map's height.
- The page is light or dark as the system is set; the switch in the header (Auto, Light, Dark)
  fixes one of them, and the browser remembers the choice. The terminal keeps its own colours in both:
  with the terminal in the window, the gear next to the switch opens the settings, where its colour
  theme, background, font, size and line height are chosen (see "The map window with the terminal").

## Three link modes

Topics are not isolated: a link from topic A to topic B says how much A sees of B.

| mode | what A's session gets from B |
|---|---|
| sees everything | B's conclusions, B's open debts, the path to B's earlier conversation, and B's own Claude Code conversation with its helpers (`konvolut read B`) |
| sees only conclusions | B's conclusions |
| occasionally looks into the data | one line: what B is about and where its card is |

A session gets the fresh card of its topic and what it sees in other topics when it starts (and
after a resume or a compaction). Before each of your messages it gets only what changed since
then: new conclusions and debts in the topics it sees, changed links, new notes. When nothing
changed, nothing is added. Archived conclusions are never sent, and notes come with the request
to decide at once what becomes of each one (see "Working the card"). Texts are kept under Claude
Code's 10 000 character limit for hook output: long lists show their latest items and point to the
card file.

## Requirements

- Linux, Python 3.10 or newer (standard library only, nothing to install). Not tested on macOS:
  a few macOS variants are there (where Chrome is, `open`, `lsof`), but nobody has run it there yet.
- [tmux](https://github.com/tmux/tmux) 3.2 or newer and [ttyd](https://github.com/tsl0922/ttyd) for the
  terminal in the map window (the default): `sudo apt install tmux ttyd`, or `brew install tmux ttyd`,
  or a ttyd binary from its [releases page](https://github.com/tsl0922/ttyd/releases).
  `konvolut start` says what is missing.
- a browser: Google Chrome (opened as an app window with a profile of its own), else Firefox, else
  the system's default browser; otherwise open the printed address yourself
- [Claude Code](https://docs.claude.com/en/docs/claude-code) (the `claude` command)
- only for the kitty terminal: [kitty](https://sw.kovidgoyal.net/kitty/) (driven through its remote
  control), and optionally the i3 window manager (terminal and canvas then open side by side on a
  free workspace)

**Honest warning.** To show what you wrote in a topic's own session on the canvas, to notice that you
stopped an agent with Esc (Claude Code runs no hook for that), to tell when you have answered an agent's
question and how many of its background tasks still run (no hook tells either), to decide whether a
session is resumed or started, and for `konvolut read`, Konvolut reads Claude Code's own session files, and
for `konvolut read` also the files of the helpers (subagents) of a session; `konvolut migrate apply`
writes session files for topics that have no session yet. Their format is not documented and may
change with any Claude Code update; when it does, the Conversation tab of the card, `konvolut read` and
`konvolut migrate extract` may miss messages, a seeded session may fail to open (see "Seeded
sessions"), a dot may go on pulsing after you stopped its agent with Esc, a "?" may stay after you
answered, and the number of background tasks may be wrong, until
`src/konvolut/sessions.py` is adapted (all knowledge of that format is in this one file). The rest uses documented features only: command line
options, hooks (SessionStart, UserPromptSubmit, Stop, StopFailure, PreToolUse for the AskUserQuestion and
ExitPlanMode tools, and PermissionRequest) and settings. The one exception is the card's requests to a
session (see "Working the card"): the map types them into the session's terminal only while it sees
Claude Code's input box on that terminal's screen (a box between two rules that starts with the prompt
sign), and it reads from the screen whether you have typed something there. If an update draws the box
differently, the requests wait, with the reason shown on the card, instead of going astray.

## Install

```
git clone https://github.com/makseq/konvolut.git && cd konvolut
bin/konvolut install                        # the konvolut command in any folder
cd /path/to/your/project && konvolut start  # topic sessions run in this folder
```

`konvolut install` puts a symbolic link `~/.local/bin/konvolut` to the checkout's `bin/konvolut`, so
the command works in any folder and a `git pull` in the checkout updates it (topic sessions and their
hooks call the checkout's own path, as without installing). Run it again and it says the command is
already installed. When `~/.local/bin/konvolut` is anything else (a file, a link to another checkout),
it names it and changes nothing. When `~/.local/bin` is not on your `PATH` (usual on macOS), it prints
the line to add to your shell profile, `export PATH="$HOME/.local/bin:$PATH"`; it never edits profiles.
To remove the command: `rm ~/.local/bin/konvolut`. Without installing, call
`/path/to/konvolut/bin/konvolut` wherever this text says `konvolut`.

The first start in a project folder creates the map of that folder with one topic (see "Where a map
lives") and records the folder as the map's project folder, where the topic sessions run. `konvolut
stop` closes the window, the terminal and the server and ends the sessions; they continue where they
were the next time you open a topic. Closing only the browser window keeps the sessions running:
`konvolut start` opens the window again.

**Updating.** Topic sessions, their hooks and the session commands run the checkout's code, so a
`git pull` reaches them at once; a running map server and an open map page keep the code they
started with. So stop each running map before you update and start it again after: `konvolut
stop`, `git pull`, `konvolut start`. To keep the sessions running instead, end only the map server
(`kill $(cat <map folder>/run/server.pid)`), update, run `konvolut start`, which then starts only the
server (it makes the map's default topic current again), and reload the map page. This matters
most when an update changes the lines of the card files, as the one that numbered conclusions and
notes did: an older server reads such lines wrongly, and deciding a note on its page damages the
note's line.

## Where a map lives

Every project folder has a map of its own, kept outside the project (so git, builds and `git clean`
never touch it): in `~/.local/share/konvolut/`, in a folder named after the project's path. `konvolut
start` in `/p/myproject` uses `~/.local/share/konvolut/p-myproject`, and every konvolut command you type
in that folder finds this map by itself. `konvolut status` names the map folder and its project folder.
In a project folder that has no map yet, `status` says so, and the commands that work with a map
(`focus`, `move`, `stop`, the card commands and the others) refuse until `init`, `start` or
`migrate apply` creates it.

- **The name** is the absolute path of the project folder with every character other than a Latin
  letter or a digit replaced by `-`, without `-` at the ends: `/work/my.app` has its map in
  `work-my-app`. A path with other characters (spaces, letters of other alphabets) or a name longer than
  40 characters is cut to at most 31 characters and ends with `-` and 8 characters of a hash of the
  path, so that it stays unique and short (the map's terminal socket must fit the length macOS allows
  for socket paths). The root folder `/` has its map in `root`.
- **Only that exact folder counts**: konvolut does not look into parent folders. A command run in
  `/p/myproject/server` uses the map of that subfolder; a map made there by mistake is one folder to
  delete.
- **Two paths with the same name** (`/p/my.app` and `/p/my-app`): a map records its project folder
  (`workdir` in its `config.json`), and a map folder that belongs to another project is never used: the
  command stops and says so. Give the second project a folder of its own with `--home`.
- **`--project PATH`**, before the command, uses the map of that project folder from anywhere, checked
  in the same way: `konvolut --project /p/myproject status`. To choose the map of another project
  folder, use `--project`. `konvolut init --workdir PATH` is the same as `konvolut --project PATH init`
  only when neither `--home` nor `$KONVOLUT_HOME` is set (a topic session sets `$KONVOLUT_HOME`); with
  either of them, the map is the one in that folder, and PATH only becomes its project folder when the
  map is new.
- **`--home PATH`**, or `$KONVOLUT_HOME`, keeps a map in a folder of your choice; that folder is used as
  it is. Which map a command uses: `--home`, else `--project`, else `$KONVOLUT_HOME`, else the map of the
  current folder (`--home` and `--project` together are refused). Topic sessions, their hooks and the
  terminal are always given their map's folder (`$KONVOLUT_HOME` or `--home`), so they never depend on
  the folder they run in.
- **Ports.** A new map gets the first port of 8765, 8775, 8785, ... that, together with the next one
  (the port of its terminal), no other map in `~/.local/share/konvolut` uses and nothing listens on at
  that moment. A map uses its `port` (8765 when its `config.json` has none) and its `terminal_port`
  (`port` + 1 when it has none). The port is written into the new map's `config.json`; `$KONVOLUT_PORT`
  still overrides it for one run. Maps kept elsewhere with `--home` are not seen by this choice: if one
  clashes, give it another `port` in its `config.json`.

## Commands

```
konvolut install                               the konvolut command in any folder (see "Install")
konvolut [--home PATH | --project PATH] COMMAND   the map of a folder you choose (see "Where a map lives")
konvolut init [--workdir PATH]                 create the map of this folder or of PATH (start does it too)
konvolut start | stop | status                 server, terminal and the map window; status names the map folder
konvolut move left|right|up|down               go to the neighbouring topic
konvolut focus TOPIC_ID                        make a topic current
konvolut new-form                              open the new-topic form on the canvas
konvolut focus-map                             give the keyboard to the map (terminal in the map window)
konvolut print-command TOPIC_ID                the claude command a topic tab runs
```

Commands for a topic session; the session calls them itself (the topic comes from `$TOPIC_ID`,
which every tab sets). They change the card files directly, so they work with or without the
server, and each answers with one line:

```
konvolut conclude "text" [--replaces N,M]      record a conclusion (it replaces conclusions N and M)
konvolut debt "text"                           add a debt
konvolut done N | drop N | reopen N            debt N is done | dropped | open again
konvolut defer N YYYY-MM-DD                    defer debt N until that date
konvolut keep N --why "..."                    a check found debt N still needed
konvolut archive N --why "..." | restore N     conclusion N no longer holds | holds again
konvolut confirm N --why "..."                 a check found conclusion N still holds
konvolut inbox N debt [--text "..."]           note N becomes an open debt (worded by --text)
konvolut inbox N noted --why "..."             note N is taken into account (or: obsolete --why "...")
konvolut note TOPIC_ID "text"                  send a note to another topic
konvolut new "name" ["first thought"] [--mode all|conclusions|sometimes|none]
```

N is the number in square brackets in the card (`3` or `[3]`); conclusions, debts and notes each
have their own numbers. `done`, `drop`, `defer` and `reopen` take `--why "one line"` (for done: the
evidence, such as a commit, a file or a command's result). `--by check` (on done, drop and archive)
and `--by build` (on done) say that the change answers one of the card's requests (see "Working the
card"); such a change needs `--why`, as `keep`, `confirm`, `archive` and the fates noted and obsolete
always do. Without `--by` a change is written as the session's own; the owner's changes come from
the page. The conclusions named by `--replaces` (`4,7`, `4, 7` or `[4] [7]`) are archived as
"replaced by" the new one in the same write, and nothing is written when one of them is not a
conclusion of the topic that holds. An option is a word of its own (`--why "..."` or `--why=...`), so
a quoted text that merely contains `--why` stays text; a word a command does not take is refused
rather than lost.

A session can also read, on demand, the original Claude Code conversation of its own topic (also
what was said before a compaction) and of the topics it sees everything in, with the helpers
(subagents) that conversation started:

```
konvolut read [TOPIC_ID] [--turns A[-B]] [--grep TEXT] [--since YYYY-MM-DD] [--page N]
konvolut read [TOPIC_ID] --agents [--grep TEXT] [--page N]
konvolut read [TOPIC_ID] --agent AGENT_ID [--grep TEXT] [--page N]
```

The topic defaults to `$TOPIC_ID`. Without options it shows the turns of the conversation: your
messages (also those typed while the agent was working) and the agent's final answers, numbered from
the start of the file; an automatic summary after a compaction is replaced by one marker line.
`--turns`, `--since` and `--grep` (any case) choose turns. `--agents` lists the helpers with their
time, kind, description, number of tool calls and the start of their report; `--agent ID` (the id or
its first 4 or more characters) shows one helper's task, its texts, one line per tool call, and its
report. The text comes in pages of at most 24 000 bytes, so it fits what Claude Code shows of a
command's output; page 1 is the oldest, without `--page` the last (newest) page is shown, and each
page names the exact commands for the previous and the next one. A session reads only its own topic
and the topics it sees everything in; in your own shell (no `$TOPIC_ID`) every topic can be read.

Keys: on the canvas the arrow keys move between topics, N opens the new-topic form; in the
terminal Ctrl+Alt+arrows and Ctrl+Alt+N do the same. Shortcuts follow the physical keys, so they
also work in a non-Latin keyboard layout. Holding Shift on the canvas shows, next to each neighbouring
topic, the arrow key that leads to it; the arrow keys still move while Shift is held. With the terminal in the map window, Ctrl+Alt+Space moves
the keyboard between the terminal and the map (both ways), M hides or shows the map side, and Ctrl+Tab,
Ctrl+Shift+Tab and Ctrl+Alt+1 to 9 switch between the open sessions' tabs above the terminal, from the
map and from the terminal alike.
On the canvas the mouse wheel zooms, and pressing on an empty spot and dragging moves the map; with
Space held, dragging moves the map from anywhere, also from a dot (which then stays in place). A double
click on an empty spot, the 0 key or "Reset view" brings back the automatic view. Dragging a dot moves it:
its centre snaps to an invisible grid of 20 canvas units, on which new topics are placed too.

Marks on a topic's dot show what its agent is doing.
- While the agent is working on your message, a ring in the topic's colour turns round its dot, bright
  at its head and fading to its tail (if your system asks for reduced motion, the dot gets a dashed rim
  instead). It stops when the agent has finished its answer, when the answer ended on an error, when you
  stopped the agent with Esc, or while it waits for you (next point), and a session that is started or
  resumed (for example after it was closed in the middle of an answer) shows no ring until you write to it.
- When the agent asks you something (a question, a plan to approve, or a permission it needs), a red dot
  with a white "?" sits at the lower left of the circle, sending out small red waves. It is not shown on
  the current topic, whose terminal shows the question, and comes back if you leave the topic without
  answering. It goes when you
  have answered a question or a plan, when you pressed Esc or wrote a new message, when the turn ended, or
  when the session was closed. A permission you give leaves no trace of its own in the session's file: its
  "?" goes only when the allowed command has finished (so it stays while a long command runs), or at once
  when you refused it. A permission a helper agent (a subagent) asks for is not in the main session's file at all:
  that "?" stays until the turn ends or you write again. A helper that runs in the background cannot ask
  you: Claude Code refuses such a call by itself, but the "?" shows all the same, until the turn ends or
  you write again.
- When the agent has answered and you have not looked at its topic since, a smaller red dot sits at the
  same place, with the same waves (the "?" goes first); it goes when you open the topic (a stay of less
  than two seconds does not count, as for the "new" marks on the card), and hovering the topic's dot shows
  the time of the answer (with its date if it was not today).
- While background tasks of the session run (commands, monitors, agents, workflows or tool calls it moved
  to the background), their number is written on the dot ("9+" above nine), and the ring turns too,
  also when the agent itself has finished its answer. Only tasks started since the session was last
  started count: none survives its Claude Code process.

Hovering a dot also says whether its topic's session is open (its tab, with the kitty terminal), how many
open debts its card has and how many undecided notes (notes whose fate is not decided yet, see "Working
the card"). Sessions opened before this version show none of these marks: they get the hooks behind them
when they are started again.

New sessions start one at a time, in the order you open their topics, and a session starts only
for a topic you stay on: walking past topics with the arrow keys starts nothing.

## Choosing the terminal

`"terminal"` in `config.json` (or `$KONVOLUT_TERMINAL`) says where the topic sessions run:

- `"embedded"` (the default): every topic session is a tmux session on a tmux server of the map's own
  (a socket in `run/`). One ttyd process serves them to the map window; the window shows the current
  topic's terminal on the left and the map and card on the right.
- `"kitty"`: a dedicated kitty window with one tab per topic next to a browser window with the canvas,
  arranged by i3 when it runs.

Change it while the map is stopped (`konvolut stop`, edit, `konvolut start`): `konvolut start` refuses
while the terminal of the other kind still runs, as its sessions would otherwise run twice.

**The map window with the terminal.** The terminal takes the full height on the left; header, map
and card are on the right. Drag the bar between them to change the widths, and "Hide" (or M) hides
Konvolut, giving the terminal the whole window; the bar then shows a button that brings Konvolut back.
Both are remembered by the browser.

Above the terminal, a bar as high as Konvolut's header holds a tab for every open session, with the
topic's colour and short name, in the order the sessions were opened (a new one is added at the end;
one that was closed and opened again moves to the end). The current topic's tab is underlined. Tabs
that do not fit scroll sideways (the mouse wheel moves them). Clicking a tab makes its topic current,
as clicking its dot does, and puts the keyboard into its terminal. Ctrl+Tab and Ctrl+Shift+Tab go to
the next and the previous tab (round at the ends), Ctrl+Alt+1 to Ctrl+Alt+9 to the tab at that place;
they work with the keyboard on the map or in the terminal (the terminal gets nothing of them), and
they leave the keyboard on its side. Chrome keeps Ctrl+Tab for itself in an ordinary browser window;
in the map's own window (the app window `konvolut start` opens) the map gets it. A map server older
than this page lists the sessions by name: the tabs then keep the order in which the page first saw
them until the map is restarted.

- Clicking a dot (or the key cap beside one) makes its topic current and puts the keyboard into its
  terminal, as clicking its tab does. The arrow keys on the map keep the keyboard on the map; a click
  on an empty spot of the map gives the map the keyboard.
- Ctrl+Alt+arrows in the terminal switch topics and keep the keyboard in the terminal: it goes into
  the new topic's terminal.
- Ctrl+Alt+N in the terminal opens the new-topic form with the keyboard in its name field; when the
  form closes, the keyboard goes back to the terminal.
- Ctrl+Alt+Space moves the keyboard from the terminal to the map (showing Konvolut if it was hidden;
  to the card while the card takes the map's place) and from the map to the terminal.
- When the current topic has no session yet, the terminal side says so; click its dot to start it.

**Settings.** The gear at the right of the header (next to the colour scheme switch) slides the map and
the card out to the left and the settings in, in their place; the gear again, or Esc, brings them back.
The header and the terminal stay. While the settings show, the map's keys do nothing, except N (a new
topic) and M (hide Konvolut); Ctrl+Alt+Space in the terminal closes them and gives the keyboard to the
map. So far they hold the terminal's look: a colour theme (ttyd's own, the look the terminal had
before, Solarized Dark, Solarized Light, Dracula, Nord and Gruvbox Dark, each shown as a small terminal
in its colours), a background over the theme's (the theme's own, a few presets or any colour; the tabs above
the terminal take it too), a font (those of JetBrains Mono, DejaVu Sans Mono, Menlo, Consolas, Ubuntu Mono, Fira
Code, Source Code Pro, Cascadia Code, Liberation Mono and Noto Sans Mono that the computer has, and the
system's monospace font), the size (11 to 24 px) and the line height (1.0 to 1.6), and "Reset to
defaults". The terminal on the left shows each change at once, every open session's terminal takes it,
and a terminal opened later starts with it. The settings are kept for every map on the computer, in
`~/.local/share/konvolut/settings.json`: a change made in one map window reaches the others within a
second, and a restarted terminal starts with them. A map server older than the page (before the map is
restarted) has no settings, and the gear is not shown; nor is it with the kitty terminal.

Each topic's terminal is loaded once and kept, so switching topics on the map is instant. When the
keyboard has to go into a terminal that is already loaded (clicking a dot or a tab, Ctrl+Alt+arrows,
Ctrl+Alt+Space, closing the form), that terminal is loaded again, which takes a fraction of a second and
loses nothing (tmux keeps the screen): the browser does not let the map page put the keyboard back into
a terminal that lost it.
Keys typed in the terminal never reach the map page, so the terminal's own keys are tmux key bindings
that call `konvolut move`, `konvolut new-form` and `konvolut focus-map`; tmux's own prefix key
(Ctrl+B) is turned off, so it reaches the program in the terminal. A new session waits up to five
seconds for its terminal to appear in the window before Claude Code starts, so that it starts at the
right size and draws its first screen once.

The mouse in the terminal belongs to tmux, so that the wheel scrolls a session's history. Text selected
with the mouse (a drag, a double click for a word, a triple click for a line) is copied to the system
clipboard when the button is released, and a small "Text copied" note shows for a moment at the bottom of
the terminal: nothing more is needed. A selection that starts at the end of the session's output ends
there: the highlight goes away and what you type goes to the program (a drag that ran up into the history
jumps back down). One made after scrolling up into the history stays: the view stays where it is, and the
highlight stays until you type or paste, or until a plain click removes it. Typing or pasting always goes
to the program: a view scrolled up into the history first returns to the end. (Without the page script
described below, keys go to tmux's scrolling while the view is scrolled up: scroll down to the end or
press q first.) tmux hands the text to a clipboard program found when the map starts: `pbcopy` on macOS
(part of the system), `xclip` or `xsel` on Linux with X11, `wl-copy` on Linux with Wayland. On Linux
without any of them, hold Shift while selecting: the browser then selects by itself and copies what it
shows (no note is shown then). Ctrl+Shift+V pastes (Cmd+V on a Mac); the right button opens the
browser's own menu.

Shift+Enter starts a new line in Claude Code's input, as in kitty: the terminal sends Ctrl+J for it,
Claude Code's line break for any terminal (Alt+Enter works too); in a shell it acts like Enter. The note,
Shift+Enter, the return to the end before typing, the tab keys typed in the terminal, the hidden
scrollbar of the terminal and a change of its look while it runs come from a small script that `konvolut
start` adds to ttyd's own page. If it cannot read that page, the terminal starts without them and `konvolut
start` says so: an empty scrollbar then shows at the terminal's right edge, partly under the last column,
and a change of the look shows only once the map is restarted.

**Access protection.** A terminal in a web page means: whoever can talk to ttyd and get a session
can run commands as you. What protects it:

- ttyd and the map server listen on 127.0.0.1 only: other computers cannot connect.
- Every terminal address carries a random token that `konvolut start` makes for each run of ttyd and
  keeps in `run/terminal.token` (readable by you only). ttyd runs `konvolut term-attach TOPIC TOKEN`
  for each terminal; it refuses unless the token matches and the topic has a session, and then attaches
  to exactly that topic's tmux session.
- The map page gets the token only from the map server, which refuses requests addressed to another
  host name or sent by a page of another site. This is what stops DNS rebinding (a web page of another
  site that makes its host name point to 127.0.0.1): ttyd's own origin check compares the page's host
  with the host it was asked for, which match in that attack, so without the token such a page could
  open a terminal.
- The map server forbids other pages to show the map in a frame of their own (X-Frame-Options and
  Content-Security-Policy headers): a page of another site could otherwise hide the map, with its
  terminal, under its own text and take the keys you type there.

What it does not protect against: other programs and other users on the same computer. They can
connect to 127.0.0.1 like the browser does, ask the map server for the token and open a terminal (the
map server itself has never had a password). Browser extensions that can read pages on 127.0.0.1 can
see the token too. The token is also visible for a moment in the process list while a terminal
connects, and ttyd's page writes it to the browser console of each frame. A page that reaches ttyd
through DNS rebinding cannot open a terminal, but ttyd sends it a window title before the token is
checked, and that title names the computer and the path of the konvolut program. Use the embedded
terminal on a computer that only you use, or choose kitty.

## Migrating an old session

A long Claude Code conversation you had before Konvolut can be brought into a map: split into
topics, with cards, links and the old messages in each topic's Conversation tab and history
file. Claude does the reading and the sorting, guided by the skill in
`.claude/skills/konvolut-migrate/`; three commands do the mechanical part:

```
konvolut [--project PATH] migrate extract SESSION [--out DIR]   turns and readable chunks of a session (file or id)
konvolut [--project PATH] migrate check DIR                     validate DIR/plan.json, show what would change
konvolut [--project PATH] migrate apply DIR [--no-sessions] [--session-chars N]
                                                                write the plan into the map
konvolut migrate install-skill                                  copy the skill to ~/.claude/skills
```

`--project PATH` names the project whose map gets the conversation (without it: the map of the current
folder, or `$KONVOLUT_HOME` inside a topic session); a new map of a project runs its topic sessions in
that folder. `--home PATH` instead puts the map into a folder of your choice; a new map there runs its
sessions in `--workdir PATH` of `apply`, by default in the folder the old session was started in. Both
options may also follow the command (`konvolut migrate check DIR --home PATH`).

In a Claude Code session started inside this repository the skill is available at once; after
`konvolut migrate install-skill` it is available in any folder. Then ask, for example, "migrate
my session <id> into a new Konvolut map" or "bring this conversation into my map". The skill:

1. finds the session file and asks whether to make a new map or to add to an existing one;
2. runs `extract`: one record per owner turn (`turns.jsonl`) and chunks of about 60 000 characters
   (`chunks/`), in a work folder (default `migrate/<session id>` in the map folder);
3. reads the chunks one at a time, keeping running notes (`notes.md`); long sessions are read by
   subagents one after another, never in parallel, to keep memory use low;
4. writes `plan.json`: 5 to 20 topics (new ones with explicit ids, labels and families, or existing
   ones), their dated conclusions and debts, links, and the topic of every turn;
5. runs `check` and shows you the summary and the turns it was unsure about, and **waits for your
   approval**;
6. runs `apply`, which creates the new topics, appends to existing cards (never rewrites them),
   adds the missing links, adds the messages to `data/past_messages.json` and writes the history
   files, keeping any history file it did not make (its own part is clearly delimited; once you edit
   that part by hand, a later apply leaves the file as it is and says so), and seeds the sessions of
   topics that have none yet (below). A history file saved while apply runs is not written: apply
   lists it as "changed during apply"; run apply again.

What is a turn: a message of yours (also one that holds only images) with the agent's final answer,
the text after its last tool call. Messages you typed while the agent was working are added to the
turn they arrived in, marked `[sent while the agent was working, HH:MM]`; when the agent reported
again later, after background work finished, that report follows under `[later HH:MM]`.

Running it again later for a session that has grown imports only what is new: the earlier turns
must still be the same (otherwise it stops and says so), the answer of the last imported turn is
refreshed, and conclusions, debts and links an earlier import added are never added again, even
after you edited, closed or removed them. `data/migrations.json` records what each import did.
Topic sessions that were already open learn about their imported conversation when they start
again. The work folder and the archive hold the whole old conversation: keep them private.

**Seeded sessions.** A topic that gets imported messages and has no Claude Code session of its own
yet gets one that already holds them: opening the topic resumes it, so the terminal shows the
imported conversation and Claude remembers it. The session starts with one note from Konvolut (this is
the earlier conversation "spring talk", tool calls are not included, the whole conversation is in the
topic's history file), then come your messages and the final answers with their own text, and a
closing marker says that the imported part ends there and what follows is new. Only compaction
summaries keep a short mark that they are not your words. A topic gets at most 400 000 characters of
this text (`--session-chars N`): when it has more, the newest messages that fit go in, never cut in the
middle, and the opening note says how many earlier ones are left out. The session is named after the
topic, so Claude Code's own session list (`claude --resume`) shows the topic's name rather than the
opening note. `--no-sessions` skips seeding. The written replies name no model, so a seeded topic opens
on your default model.
- A topic that already has a session keeps it untouched: its imported messages are in the card's
  Conversation tab and the history file, and the session learns where they are when it starts again.
- A later apply writes a seeded session again with the new messages as long as you have not continued
  it (the file is still exactly as the import wrote it); a session you have continued is left alone and
  the new messages are in the Conversation tab and the history file only.
- The Conversation tab shows the imported messages once: their copies in the topic's own session
  are not repeated as new work (the import marks the lines it writes with a field Claude Code ignores;
  sessions seeded by older versions, with a note in front of every message, are recognised too).
- This relies on Claude Code resuming a session file it did not write (tested with Claude Code
  2.1.332; the format is undocumented). If a later version refuses such a file, the topic's tab shows
  Claude Code's error; delete the seeded file (its path is in `data/migrations.json`) and the topic
  starts an empty session, as without seeding. The Conversation tab and the history file still hold the
  imported conversation either way.

## Working the card

**Who and why.** The head line of every item says who changed it last and when, in short words:
"dropped · by check · 2 Dec", "archived · manually · 2 Nov", "became debt [11] · by session · 2 Dec",
or "checked 2 Dec" on an open debt or a conclusion that a check found still true. "Manually" is you on
the page, "by session" the topic's session on its own, "by check" and "by build" the session answering
one of the requests below. When a reason was given, these words are a button: a click, Enter or Space
opens a small box with the reason and, under it, who and the full time; Esc, a click elsewhere or a
second click closes it. An item closed before this was recorded shows its status and day alone ("done ·
2 Mar").

**Your own changes** work with either terminal. A debt is done, dropped, deferred until a date or
reopened. A conclusion is archived (sessions stop receiving it, and it moves to the folded "Archived"
list) or restored. A note from another topic gets its fate: "make a debt" (an open debt with the note's
text), "noted" (you have taken it into account) or "obsolete" (it no longer matters); "back to inbox"
makes it undecided again, except for a note that became a debt (its debt carries on). The Inbox lists
the undecided notes, and they are what its count, the count on the Debts tab and a dot's tooltip
count; the decided ones are in the folded "Decided" list. The Conclusions tab counts the conclusions
that hold.

**Requests to the session**, only with the terminal in the map window:

- "check" on an open or deferred debt: the session looks whether it is still needed. It marks the debt
  done only with evidence (a commit, a file, a command's result), drops it when it has lost its meaning,
  and otherwise keeps it (the debt stays as it was, marked "checked"), always with the reason.
- "build" on an open debt: the session implements it and marks it done with what was done, or says in
  one line what is missing.
- "check all" at the top of the Debts column: one request for all open debts, which the session ends
  with one line such as "checked 12: 3 done, 2 dropped, 7 kept". While it is there, the single debts'
  "check" does nothing (their "build" still works).
- "check" on a conclusion that holds, and "check all" at the top of the Conclusions tab: the session
  confirms each conclusion that still holds (marked "checked", with why) and archives each one that does
  not, with the reason ("replaced by [M]" when a newer conclusion replaces it).
- "process" at the top of the Inbox: the session decides the fate of every undecided note. With no
  undecided note it reads "processed" and does nothing.

A request is one line of text that starts with "Konvolut request:" and names the exact konvolut
commands to run. The map types it into the topic's terminal and presses Enter, as if you had typed it,
so you watch the session work on it in the terminal on the left and can argue with its verdict there.
A busy session gets it at once: Claude Code queues it and shows it to the agent at its next step. A
line next to the button (under the heading for a whole column) says where the request is: "waiting to
be sent", "sending…", "sent to the session", or:

- "opening the session…": the topic had no open session, so the map opened it at once (in the
  background if you have moved on to another topic) and sends the request once Claude Code is ready;
- "held: the session is asking you something": a question, a plan or a permission waits for your
  answer, and typed text would answer it, so the request waits until it is answered;
- "held: the session is starting, or shows a menu or a dialog": no input box is on its screen;
- "held: you have unsent text in the session's input": the request waits until you send or clear it.

A sent request stays on the card until every item it named has changed there since (the session's
verdict, or a change of your own), or until the session closes; a build the session could not finish
leaves its debt as it was, so its line stays until you forget it. The small x on the line withdraws a
request that is held, or forgets one that was sent (the session keeps it). The same request cannot be
made twice while its line is there: its button says so in its tooltip and does nothing, as does a
button with nothing to do. A request that waits is made again from the card right before it is typed,
so it names the items as they are then. A request that cannot be sent is removed, and the message bar
says why, for example: the card changed while it waited and left it nothing to do (you decided the
only undecided note yourself), the session did not open within 30 seconds, the terminal stopped
answering for 30 seconds, or a dialog opened or you typed in the session while the request was being
typed. In those last two cases nothing is pressed, and the request's text may be left in the session's
input or in a question's answer field. Requests are kept in the map server's memory only: when the
server restarts, the held ones are lost (click again; the sent ones are already in the session).

With the kitty terminal the request buttons are not shown: before the map types into a session it
reads the session's input box from the screen, which it can do only with tmux so far. Everything else
in this section works with kitty too.

Sessions learn the commands from their start-up text. A session that was already running when
Konvolut was updated is told about them once: with your next message, or when it is resumed or its
conversation is compacted, whichever comes first.

## Card file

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

An item is stamped with the local date and time to the second when it was written; a debt's stamp
is that of its last status change. Items written before the program wrote times carry the date
alone and keep it. A deferral's `until` is a date. Conclusions, debts and notes each have their own
numbers in square brackets; a line without one (added by hand, or written by an older version) gets
the next free number the next time the program writes the card, which it does before it shows that
number anywhere.

A numbered line may end with a tail that says who changed the item last and why: `by owner` (you, on
the page), `by session`, `by check` or `by build`, then, after a colon, the reason in one line. A
reason never holds `·` (the program writes a comma for it), and the program writes an item whose own
text ends like a tail with a comma there, so the line reads back the same. On a debt the tail is just
that, or `checked STAMP by check: ...` when a check kept it (its own stamp stays that of its last
status change). On a conclusion it is `archived STAMP by ...` (sessions no longer receive it) or
`checked STAMP by check: ...`. A note is `new` until its fate is decided and `read` after, and its
tail names the fate: `noted`, `obsolete` or `debt [N]` (the debt it became), with a stamp of its own;
a `read` note without a tail counts as noted (an older version's "mark read"). You can do the same by
hand: add ` · archived by owner` to archive a conclusion, delete the tail to restore it.

The parser is lenient (`- [ ] text`, `- [x] text`, a debt line without number or status) and never
touches lines and sections it does not know. A tail is read only on a numbered line: a line without a
number is read exactly as older versions read it, all of its rest being text. Every change re-reads the
file under one lock and replaces it in one step, so your edits and the sessions' edits do not overwrite
each other.

## Configuration

`config.json` in the map folder; every key is optional:

| key | default | meaning |
|---|---|---|
| `workdir` | the project folder of the map | project folder the topic sessions run in |
| `claude_projects_dir` | `~/.claude/projects` | where Claude Code keeps session files |
| `claude_session_dir` | derived from `workdir` | this project's session folder, if it cannot be derived |
| `port` | 8765; a new map gets a free one | port of the map server (127.0.0.1 only; see "Where a map lives") |
| `dwell` | 1.2 | seconds you stay on a topic before its session starts |
| `terminal` | `"embedded"` | `"embedded"` (tmux and ttyd, in the map window) or `"kitty"` |
| `terminal_port` | `port` + 1 | port of ttyd (127.0.0.1 only) |
| `terminal_options` | see below | options of the terminal in the window, merged over the defaults |
| `claude`, `tmux`, `ttyd`, `kitty`, `kitten` | found on `PATH` | paths of the programs |

`terminal_options` are ttyd's client options (xterm.js options and a few of ttyd's own); the defaults
are `{"fontSize": 15, "fontFamily": "JetBrains Mono, DejaVu Sans Mono, Menlo, Consolas, monospace",
"disableLeaveAlert": true, "scrollback": 0}`. The history of a session is tmux's (the mouse wheel
scrolls it), so the terminal keeps none of its own and shows no scrollbar. What is chosen in the page's
settings (the theme, `fontFamily`, `fontSize`, `lineHeight`) goes over them; "Reset to defaults" there
brings back these.

`~/.local/share/konvolut/settings.json` holds the settings chosen in the page, the same for every map:
`{"terminal": {"theme": "dracula", "fontFamily": "Fira Code", "fontSize": 16, "lineHeight": 1.2}}`, every
key optional. Unknown keys and values out of range are ignored. The themes' colours are in
`src/konvolut/web/terminal-themes.json`, each with the address it was taken from.

Environment: `KONVOLUT_HOME`, `KONVOLUT_PORT`, `KONVOLUT_DWELL`, `KONVOLUT_TERMINAL`,
`KONVOLUT_TERMINAL_PORT`, `KONVOLUT_SOCK` (kitty socket), `KONVOLUT_SETTINGS` (another file for the
settings of the page, instead of `~/.local/share/konvolut/settings.json`), `KONVOLUT_KEEP_WORKSPACE=1`
(i3: stay on the current workspace).
Test mode: `KONVOLUT_CMD='printf "%s\n" "$@"; sleep 100000' konvolut start` runs this shell
command in the topic tabs instead of Claude (the would-be claude command line comes as `"$@"`).

## Layout

```
bin/konvolut            the command (runs from a checkout)
src/konvolut/
  config.py             where a map lives, its settings
  settings.py           the settings chosen in the page, the same for every map (the terminal's look)
  storage.py            write lock, atomic replace
  cards.py              card parser, renderer and actions
  state.py, layout.py   the map: topics, links, arrow-key neighbours, free spots for new topics
  sessions.py           Claude Code's session files (the undocumented part)
  history.py            what the Conversation tab of the card shows
  context.py            texts for sessions: start-up, session start, per-prompt changes
  migrate.py            konvolut migrate: extract, check, apply, install-skill
  claude.py             claude command line, hooks and permissions of a topic session
  commands.py           the session commands
  delivery.py           requests of the card's buttons to a topic's session: the queue, the thread that
                        types them in, when they are finished
  reader.py             konvolut read: a topic's own conversation and its helpers, page by page
  visits.py             what is "new" since your last visit of a topic
  terminal.py           terminal interface: tmux sessions (the terminal in the map window) and kitty;
                        the access check of `konvolut term-attach`; typing a request into a session
                        (tmux only)
  launcher.py           switching topics, start queue
  server.py             HTTP API and static files
  desktop.py, cli.py    start / stop / status, the command line
  web/                  the canvas page: Preact function components written with htm (no build step),
                        nothing loaded from the internet
    index.html, style.css
    terminal-themes.json  the terminal's colour themes (read by the page and by settings.py)
    vendor/             Preact and htm as published (see its README.md); only js/lib.js imports them
    js/main.js          entry point: draws the page, polls the server
    js/lib.js           the libraries for the components
    js/store.js         the state the components are drawn from
    js/api.js           polling the map state and applying it; sending changes
    js/view.js          zoom, pan and the automatic view
    js/keys.js          keyboard (shortcuts follow the physical keys)
    js/settings.js      the settings panel's state: saving one at a time, sending the look to the terminals
    js/look.js          the terminal's look from the settings, and the order of saves (tested with node)
    js/edges.js         the routes of the current topic's links on the map (plain geometry, tested with node)
    js/rich.js          the file paths and `code` in the texts of card items (tested with node)
    js/order.js         the order of card items on the page, newest first (tested with node)
    js/fates.js         the card's words for who changed an item, when and why, and for a request's
                        state (tested with node)
    js/dates.js, constants.js, icons.js, marks.js   small shared parts (icons: the line icons of the
                        buttons; marks: the moving marks of a dot, for the map and the legend)
    js/theme.js         a classic script run before the stylesheet: the chosen colour scheme, so the
                        page never shows the other one first
    js/components/      App, Header (with the message bar), MapCanvas (+ Legend), MapSplit (the bar
                        between the map and the card), Card (its tabs; the Conversation tab is
                        HistoryPanel, the link form's topic and mode choosers are Choosers),
                        NewTopicDialog, Toast, TerminalPane: the terminal in the map window
                        (a frame per topic, the tabs of the open sessions above it, the divider,
                        hiding Konvolut), and SettingsPanel (the gear's panel)
.claude/skills/konvolut-migrate/SKILL.md   the skill that migrates an old session into a map
tests/                  python3 -m pytest   (a few seconds; no Claude, kitty, ttyd, browser or network;
                        the tests that need tmux skip themselves without it, the tests of the link
                        routing, of the card texts' paths, of the card items' order, of the card's
                        who-and-why words, of the settings panel's logic and of the terminal page's
                        script (tests/js/) without node)
```

The map folder holds `config.json`, `state.json` (topics, places, colours, links, session ids),
`cards/`, optional `history/` (an earlier conversation of a topic as one file the session may
search), `data/visits.json`, optional `data/past_messages.json` (imported earlier messages for the
Conversation tab), optional `data/migrations.json` (what each import did) and `migrate/` (work
folders of imports), and `run/` (logs, pid files, sockets, the tmux configuration, the terminal's
access token, browser profile, session settings, and `activity/`: when each session last got a message
from you, when its agent last finished answering, when it last asked you something, and when its Claude
Code process started).

## More

Design records (what was decided, why, and what is still open) and research notes are in
[docs/](docs/README.md).

## License

Konvolut is released under the [Apache License 2.0](LICENSE). Copyright 2026 makseq.
