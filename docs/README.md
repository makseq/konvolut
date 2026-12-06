# Konvolut documentation

This folder holds the user guide (how to install and use Konvolut, page by page), and the project's
working material that is worth keeping next to the code: design records (what was decided for a feature,
why, what was rejected, what review changed and what is still open) and research notes (evaluations of
options, with their sources and dates). The README at the top of the repository is a short overview; the
user guide is the full reference, and the design records explain how Konvolut came to be the way it is.

## Index

User guide:

- [guide/install.md](guide/install.md): requirements, installing, starting and stopping, updating,
  uninstalling, where a map lives, what Konvolut relies on and adds to Claude Code, and what to do when
  something goes wrong.
- [guide/using-the-map.md](guide/using-the-map.md): the window, your first session, topics and families,
  the card, links between topics, referring to a topic in a message (`#id`), moving around the map,
  searching the conversations (Ctrl+F), the marks on the dots, and when sessions start.
- [guide/terminal.md](guide/terminal.md): choosing the terminal, the terminal in the map window with its
  tabs, keys and settings, the time above each message, selecting and copying, Shift+Enter, and access
  protection.
- [guide/commands.md](guide/commands.md): the map commands, the card commands of topic sessions,
  `konvolut read`, and topic ids.
- [guide/migrate.md](guide/migrate.md): bringing an old Claude Code session into a map, running it again
  for a session that has grown, seeded sessions, and the options.
- [guide/files-and-configuration.md](guide/files-and-configuration.md): the card file, `config.json`, the
  terminal options, `settings.json`, the environment variables, and what a map folder holds.
- [code-layout.md](code-layout.md): for contributors, the files of the repository and the tests.

Design records:

- [design/migrate.md](design/migrate.md): bringing an old Claude Code session into a map (extract,
  check, apply, the skill, seeded sessions).
- [design/session-reader.md](design/session-reader.md): `konvolut read`, a topic's own conversation and
  its helpers, page by page, for topic sessions, and with `--card` what holds now on a topic's card.
- [design/preact-page.md](design/preact-page.md): the map page rewritten on Preact and htm, without a
  build step.
- [design/map-per-project.md](design/map-per-project.md): one map per project folder, `--project`, port
  choice for new maps, `konvolut install`.
- [design/card-tabs-and-look.md](design/card-tabs-and-look.md): the card in tabs, item stamps to the
  second, its lists newest first, the Auto, Light and Dark scheme, marks outside the dots, links in
  45-degree runs (one line per neighbour, routed by a small search), a topic's own colour.
- [design/terminal-selection.md](design/terminal-selection.md): mouse selection, the "Text copied" note,
  Shift+Enter and typing in the embedded terminal (tmux bindings, the script added to ttyd's page).
- [design/session-tabs-and-settings.md](design/session-tabs-and-settings.md): the tabs of the open sessions
  above the terminal (their order, Ctrl+Tab and Ctrl+Alt+digit from the map and from the terminal), and the
  settings panel behind the gear in the header (the terminal's colour theme, background, font, size and
  line height, kept for all maps and sent to the running terminals).
- [design/card-actions.md](design/card-actions.md): working a card: numbered conclusions and notes, who changed
  an item, when and why, the fate of a note, archived conclusions, the new session commands, the card's
  buttons that type a request (check, build, check all, process) into the topic's own session, and how a
  session is told what stops holding.
- [design/topic-references.md](design/topic-references.md): referring to a topic in a message (`#id`,
  `#id:all`, `#id:conclusions`, `#id:sometimes`): the list under Claude Code's input box (a Claude Code mod),
  what the message carries, and the grant that lets `konvolut read` show the topic until the next message.
- [design/message-times.md](design/message-times.md): the green date and time above each message of a topic
  session (the same mod), where the time comes from, and why Claude Code's own setting was not used.

## For contributors

### Rules

Everything here goes into git and is published with the repository.

- **English only.** No letters of other alphabets; use straight quotes and "-" or ":" rather than
  typographic quotes and dashes.
- **No personal data.** No names of people, no account or subscription details, no usage or spending
  figures of anyone, no session ids, no paths of a particular machine. Use neutral placeholders: "the
  map folder", "the checkout", `~/.local/share/konvolut/<name>`, `/p/myproject`.
- **About Konvolut only.** Other projects are never named, and nothing about what they contain is
  copied here; "another project" is enough.
- **Facts match the code on main.** Where a plan differs from what was built, describe what was built
  and say briefly what changed and why. Name the commits where a feature landed.
- **Readable for someone who was not there.** Full sentences; a technical term or a file name comes
  with what it means.
- **Pictures only in `images/`.** Screenshots and other pictures go into `docs/images/`; no other binary
  file belongs in the repository.

`tests/test_repo_hygiene.py` checks every file in the checkout, untracked files included (only `.git`,
`__pycache__`, `.pytest_cache`, `.venv`, `build` and `dist` are skipped). It fails on:

- any non-ASCII letter;
- a home-folder path (`/home/<name>` or `/Users/<name>`);
- anything that looks like an e-mail address;
- a binary file anywhere except pictures (`.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`) in `docs/images/`;
- a map data file: any file named `state.json`, `config.json` or `visits.json`.

Before committing a change here, run:

```
python3 -m pytest -q tests/test_repo_hygiene.py
```

### Layout

- `guide/<page>.md`: the user guide, one page per subject (see the index above).
- `images/`: the pictures the README and the guide show (the screenshots of the map window, dark and
  light).
- `code-layout.md`: for contributors, what each file of the repository does and how the tests run.
- `design/<topic>.md`: one record per feature. It starts with its status (implemented, partly, open),
  its date and the commits on main where it landed, then: problem, decisions and reasons, rejected
  options, what review changed, open items.
- `research/<topic>.md`: an evaluation of an option, with dated sources and a recommendation.
