[Konvolut](../README.md) / [Documentation](README.md) / Code layout

# Code layout

This page is for contributors: what each file of the repository does and how the tests run.

## Layout

```
bin/konvolut            the command (runs from a checkout)
pyproject.toml          the package's name and version (Python 3.10 or newer, no dependencies), pytest settings
src/konvolut/
  __init__.py           the package and its version; its docstring lists the modules from the bottom up
  __main__.py           python3 -m konvolut runs the command line
  errors.py             the one exception whose message is shown to people as it is
  config.py             where a map lives, its settings
  settings.py           the settings chosen in the page, the same for every map (the terminal's look)
  storage.py            write lock, atomic replace
  cards.py              card parser, renderer and actions
  state.py, layout.py   the map: topics, links, arrow-key neighbours, free spots for new topics
  sessions.py           Claude Code's session files (the undocumented part)
  history.py            what the Conversation tab of the card shows
  search.py             the keyword search over the messages of the Conversation tabs (Ctrl+F; plain functions)
  context.py            texts for sessions: start-up, session start, per-prompt changes (also what stopped
                        holding and the owner's changes to the own card), the topics a message refers to
                        (#id) and their grants for `read`, the read --card view; the delivery records of
                        what each session was told
  migrate.py            konvolut migrate: extract, check, apply, install-skill
  claude.py             claude command line, hooks and permissions of a topic session, and the copy of the
                        Claude Code mod each session is started with
  claude_mod/           that mod (TypeScript run by Claude Code itself, no build step): typing "#" in a
                        session's input box lists the map's other topics (hooks/register.ts), and a green
                        date and time stands above each message (hooks/times.ts, from the session file);
                        its tests (hooks/*.test.ts) run with `claude plugin test`
  commands.py           the session commands
  delivery.py           requests of the card's buttons to a topic's session: the queue, the thread that
                        types them in, when they are finished
  reader.py             konvolut read: a topic's own conversation and its helpers, or with --card its
                        card as the asking session may see it, page by page
  visits.py             what is "new" since your last visit of a topic
  terminal.py           terminal interface: tmux sessions (the terminal in the map window) and kitty;
                        the access check of `konvolut term-attach`; typing a request into a session
                        (tmux only)
  ttyd_page.js          the script konvolut start adds to ttyd's page (Shift+Enter, "Text copied", typing
                        returns to the end, the hidden scrollbar, tab keys and Ctrl+F, the look; tested
                        with node)
  launcher.py           switching topics, start queue
  server.py             HTTP API and static files
  desktop.py, cli.py    start / stop / status, the command line
  web/                  the map page: Preact function components written with htm (no build step),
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
    js/search.js        the query a search sends, its words and their marks in a text (tested with node)
    js/fates.js         the card's words for who changed an item, when and why, and for a request's
                        state (tested with node)
    js/dates.js, constants.js, icons.js, marks.js   small shared parts (icons: the line icons of the
                        buttons; marks: the moving marks of a dot, for the map and the legend)
    js/theme.js         a classic script run before the stylesheet: the chosen colour scheme, so the
                        page never shows the other one first
    js/components/      App, Header (with the message bar), MapCanvas (+ Legend), MapSplit (the bar
                        between the map and the card), Card (its tabs; the Conversation tab is
                        HistoryPanel, the link form's topic and mode choosers are Choosers),
                        NewTopicDialog, SearchDialog (Ctrl+F), Toast, TerminalPane: the terminal
                        in the map window (a frame per topic, the tabs of the open sessions above
                        it, the divider, hiding Konvolut), and SettingsPanel (the gear's panel)
.claude/skills/konvolut-migrate/SKILL.md   the skill that migrates an old session into a map
docs/                   the user guide, design records and research notes (see docs/README.md)
tests/                  python3 -m pytest (see Tests below)
  js/                   the node scripts that check the page's logic
  fixtures/             a small invented Claude Code session file for the tests
```

What a map folder holds at run time is described in
[The map folder](guide/files-and-configuration.md#the-map-folder).

## Tests

```
python3 -m pytest
```

- The whole suite needs no Claude, kitty, ttyd, browser or network. It takes about a minute and a quarter,
  most of it in the tests of the terminal in the map window, which drive a real tmux.
- The tests that need tmux skip themselves without it.
- Without node, these tests skip themselves too: the tests of the link routing, of the card texts' paths,
  of the card items' order, of the card's who-and-why words, of the search's words and marks, of the
  settings panel's logic and of the terminal page's script (their scripts are in `tests/js/`).
- No test reads or writes your real maps or Claude Code's projects folder: the tests use temporary
  folders. The real `claude` program runs in two tests only, `claude plugin validate` and `claude plugin
  test` on the mod in `src/konvolut/claude_mod/` (Claude Code's engine on the mod's own files: no session,
  no model); without `claude` on the PATH they skip themselves.
- `tests/test_repo_hygiene.py` checks the repository itself (see the rules in [docs/README.md](README.md)).
