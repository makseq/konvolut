# Konvolut project documents

This folder holds the project's working material that is worth keeping next to the code: design
records (what was decided for a feature, why, what was rejected, what review changed and what is
still open) and research notes (evaluations of options, with their sources and dates). The README at
the top of the repository describes how to use Konvolut; these documents explain how it came to be
the way it is.

## Rules

Everything here goes into git and is published with the repository.

- **English only.** No letters of other alphabets; `tests/test_repo_hygiene.py` fails on any
  non-ASCII letter, on home-folder paths and on e-mail addresses.
- **No personal data.** No names of people, no account or subscription details, no usage or spending
  figures of anyone, no session ids, no paths of a particular machine. Use neutral placeholders: "the
  map folder", "the checkout", `~/.local/share/konvolut/<name>`, `/p/myproject`.
- **About Konvolut only.** Other projects are never named, and nothing about what they contain is
  copied here; "another project" is enough.
- **Facts match the code on main.** Where a plan differs from what was built, describe what was built
  and say briefly what changed and why. Name the commits where a feature landed.
- **Readable for someone who was not there.** Full sentences; a technical term or a file name comes
  with what it means.

Before committing a change here, run:

```
python3 -m pytest -q tests/test_repo_hygiene.py
```

## Layout

- `design/<topic>.md`: one record per feature. It starts with its status (implemented, partly, open),
  its date and the commits on main where it landed, then: problem, decisions and reasons, rejected
  options, what review changed, open items.
- `research/<topic>.md`: an evaluation of an option, with dated sources and a recommendation.

## Index

- [design/migrate.md](design/migrate.md): bringing an old Claude Code session into a map (extract,
  check, apply, the skill, seeded sessions).
- [design/session-reader.md](design/session-reader.md): `konvolut read`, a topic's own conversation and
  its helpers, page by page, for topic sessions.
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
  settings panel behind the gear in the header (the terminal's colour theme, font, size and line height, kept
  for all maps and sent to the running terminals).
- [design/card-actions.md](design/card-actions.md): working a card: numbered conclusions and notes, who changed
  an item, when and why, the fate of a note, archived conclusions, the new session commands, and the card's
  buttons that type a request (check, build, check all, process) into the topic's own session.
- [research/deepseek-as-model.md](research/deepseek-as-model.md): DeepSeek as the model behind topic
  sessions; evaluated 2026-11-29, recommendation: do not switch.
