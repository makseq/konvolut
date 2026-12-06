<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img alt="" src="docs/images/logo-light.svg" width="80">
  </picture>
</p>

<h1 align="center">Konvolut</h1>

<p align="center">
  <b>A local map of topics for Claude Code.<br>
  Every line of work gets its own session and its own card, all in one browser window.</b>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-blue"></a>
  <img alt="Python 3.10 or newer" src="https://img.shields.io/badge/python-3.10%2B-blue">
  <img alt="Platform: Linux" src="https://img.shields.io/badge/platform-Linux-lightgrey">
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/konvolut-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/konvolut-light.png">
  <img alt="The Konvolut window: on the left, the terminal with the Claude Code session of a topic called Docs and the tabs of three open sessions above it; on the right, a map of ten topics drawn as dots, and below it the Docs card with its inbox of notes from other topics and its open debts." src="docs/images/konvolut-light.png">
</picture>

<p align="center"><sub>Konvolut's own development map: the Docs topic's session on the left, the map and the Docs card on the right.</sub></p>

## Why

A Claude Code session rarely stays on one subject. It starts on one problem, wanders into a second, picks
up a side question and comes back. A few hours later the decision from the first ten minutes is buried
hundreds of messages up, compaction (the summary Claude Code writes when a conversation grows too long)
has squeezed it into a line, and every new question is answered with all those ideas crowded into one
context.

Konvolut gives every line of work a place of its own:

- **One topic, one session, one card.** Each topic runs its own Claude Code session, so its context stays
  on one subject. Its card keeps the topic's conclusions, its debts (what is still open) and notes from
  other topics.
- **Topics on a map, with links.** Topics are dots on a map beside the terminal; switching topics switches
  the session. A link says how much one topic sees of another.
- **Sessions keep their own records.** Each session is told to write a decision to its card as soon as it
  is made, to note what is left open, and to offer a new topic when you move to another subject.

Konvolut itself runs on your computer and loads nothing from the internet; the sessions are ordinary
Claude Code sessions. The name comes from Walter Benjamin's Arcades Project, where notes and
excerpts are sorted by theme into bundles, each of them a *Konvolut*.

## Quick start

**You need:** Linux, Python 3.10+ (nothing to install with pip), [tmux](https://github.com/tmux/tmux) 3.2+
and [ttyd](https://github.com/tsl0922/ttyd) (they put the terminal into the page), a clipboard program
(xclip, xsel or wl-copy) and [Claude Code](https://docs.claude.com/en/docs/claude-code). Google Chrome is
recommended; Firefox or your default browser work too. macOS is untested; Windows is not supported.

### 1. Install

```sh
sudo apt install tmux ttyd xclip   # or a ttyd binary from https://github.com/tsl0922/ttyd/releases
git clone https://github.com/makseq/konvolut.git
cd konvolut
bin/konvolut install               # puts the konvolut command on your PATH (~/.local/bin)
```

If `~/.local/bin` is not on your `PATH`, `install` prints the line to add to your shell profile.

### 2. Bring in an existing conversation

```sh
konvolut migrate install-skill     # teaches Claude Code how to migrate a session
cd /path/to/your/project
claude --resume                    # reopen the old conversation
```

Then ask Claude: *"Migrate this session into a new Konvolut map."* It reads the conversation part by
part, proposes 5 to 20 topics with their conclusions, debts and links, and **waits for your approval**
before writing anything. When it is done, leave Claude (`/exit`) and open the map in the same folder:

```sh
konvolut start
```

Each topic opens with its share of the old conversation, and Claude remembers it. More in
[Migrating an old session](docs/guide/migrate.md).

### 3. Or start fresh

```sh
cd /path/to/your/project
konvolut start
```

A window opens: the current topic's terminal on the left, the map and its card on the right. A fresh map
holds one topic, "First topic", whose Claude Code session starts by itself. Talk to Claude as usual. When
the subject changes, accept Claude's offer of a new topic or press <kbd>N</kbd>. Closing the window keeps
the sessions running (`konvolut start` opens it again); `konvolut stop` ends them, and each topic
continues where it was next time. More in [Your first session](docs/guide/using-the-map.md#your-first-session).

> [!NOTE]
> The terminal in the page is meant for a computer only you use: other users and programs on the same
> computer could open it ([Access protection](docs/guide/terminal.md#access-protection)). Some features
> read Claude Code's session files, whose format is not documented, so a Claude Code update can break
> them until Konvolut catches up ([What Konvolut relies on](docs/guide/install.md#what-konvolut-relies-on)).
> Your own Claude Code settings are never changed.

## Features

**A map of your topics.** Every line of work is a dot; related topics share a family colour. The current
topic is ringed and its links are drawn as lines; the number on a dot's corner counts its open debts.
Scroll to zoom, drag to move the map or a dot. [More](docs/guide/using-the-map.md#topics)

**One session per topic, in one window.** The current topic's Claude Code session fills the terminal on
the left, with a tab for every open session above it. A session starts only for a topic you stay on, so
walking past topics starts nothing. Prefer a separate terminal? Sessions can run as tabs of a kitty window
instead. [More](docs/guide/terminal.md)

**Cards that sessions keep up to date.** Conclusions, debts and an inbox of notes from other topics.
Sessions write them with short commands (`konvolut conclude`, `konvolut debt`, `konvolut note`), and every
item says who changed it last, when and why. You close debts, archive conclusions that no longer hold and
decide what becomes of each note. What changed since your last visit is marked "new". Each card is a plain
Markdown file. [More](docs/guide/using-the-map.md#the-card)

**Ask a topic's session from its card.** Buttons on the card ask the topic's own session to check whether
a debt is still needed, to build it, to check every conclusion or to sort out the inbox. The request is
typed into the session's terminal, so you watch it work and can argue with its verdict there.
[More](docs/guide/using-the-map.md#working-the-card)

**Links in three modes.** A link from topic A to topic B says how much A's session sees of B. Make one in
A's Settings tab: choose B, a mode, and press Link. [More](docs/guide/using-the-map.md#links-between-topics)

| Mode | What A's session gets from B |
|---|---|
| sees everything | B's conclusions and open debts, and B's own conversation to read (`konvolut read`) |
| sees only conclusions | B's conclusions |
| occasionally looks into the data | one line: what B is about and where its card is |

A session gets all it sees when it starts and after a compaction; before each of your messages, only what
has changed.

**Refer to a topic in a message.** Type `#` in a session's input box to pick another topic from a list;
`#garden:all`, `#garden:conclusions` or `#garden:sometimes` gives that one message what such a link would show,
and the map stays as it is. [More](docs/guide/using-the-map.md#referring-to-a-topic-in-a-message)

**The time of every message.** A green `> 2026-10-12 23:10:20` above each of your messages and each reply in
a topic session, kept when the session is opened again. [More](docs/guide/terminal.md#the-time-of-each-message)

**Live marks on the dots.** See which agents need you without opening their topics: a turning ring while
an agent works, a red "?" when it asks you something, a small red dot when it has answered and you have
not looked yet, and a number for background tasks still running. [More](docs/guide/using-the-map.md#marks-on-the-dots)

**Search your conversations.** Ctrl+F, on the map or in the terminal, finds the words you remember in your
messages of every topic or of the current one, and in the agent's answers if you like; open a result to
read the whole exchange, or go to its topic. [More](docs/guide/using-the-map.md#search)

**Earlier conversations on demand.** `konvolut read` pages through a topic's own Claude Code conversation,
including what a compaction summarised away, and the helpers (subagents) it started. Sessions use it to
look things up in their own topic and the topics they see everything in. [More](docs/guide/commands.md#reading-a-topics-conversation)

**Your look.** Light or dark page (follows the system, or fix it in the header), and the gear opens the
terminal's settings: six colour themes, a background, the font, its size and line height.
[More](docs/guide/terminal.md#settings)

### Keys

| | On the map | In the terminal |
|---|---|---|
| Neighbouring topic | <kbd>&larr;</kbd> <kbd>&rarr;</kbd> <kbd>&uarr;</kbd> <kbd>&darr;</kbd> | <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+arrows |
| New topic | <kbd>N</kbd> | <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>N</kbd> |
| Keyboard to the other side | <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Space</kbd> | <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Space</kbd> |
| Next or previous session tab | <kbd>Ctrl</kbd>+<kbd>Tab</kbd>, <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Tab</kbd> | the same |
| Session tab 1 to 9 | <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>1</kbd> ... <kbd>9</kbd> | the same |
| Search the conversations | <kbd>Ctrl</kbd>+<kbd>F</kbd> | the same |
| Hide Konvolut, terminal only | <kbd>M</kbd> | |
| Automatic view of the map | <kbd>0</kbd> | |
| New line in Claude Code's input | | <kbd>Shift</kbd>+<kbd>Enter</kbd> |

Shortcuts follow the physical keys, so they work in any keyboard layout. [All keys](docs/guide/terminal.md#moving-the-keyboard)

## Documentation

- [Install and run](docs/guide/install.md): requirements, updating, uninstalling, where a map lives,
  troubleshooting.
- [Using the map](docs/guide/using-the-map.md): the window, topics, cards, links and marks.
- [The terminal](docs/guide/terminal.md): session tabs, settings, copying text, the kitty alternative,
  access protection.
- [Commands](docs/guide/commands.md): every command, `konvolut read` and topic ids.
- [Migrating an old session](docs/guide/migrate.md): how an import works and importing again.
- [Files and configuration](docs/guide/files-and-configuration.md): the card file, `config.json`,
  `settings.json`, environment variables.
- [Design records and research notes](docs/README.md): what was decided for each feature, and why.
- [Code layout](docs/code-layout.md): the source files and the tests, for contributors.

## License

Konvolut is released under the [Apache License 2.0](LICENSE). Copyright 2026 makseq.
