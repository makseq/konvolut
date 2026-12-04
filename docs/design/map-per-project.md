# One map per project folder

- **Status:** implemented.
- **Date:** 2026-11-29.
- **Commits on main:** `a4ae88b` (One map per project folder, found from the folder; konvolut
  install); `4c587d5` (the command-line summary says that `--project` works with every map command).
- **Code:** `src/konvolut/config.py` (`map_name`, `choose_home`, `open_map`, `new_port`),
  `src/konvolut/cli.py` (options, `install`), `src/konvolut/migrate.py` (`new_map_workdir`). Tests:
  `tests/test_config.py`, `tests/test_migrate.py`. User-facing description: the user guide,
  [Install](../guide/install.md#install) and [Where a map lives](../guide/install.md#where-a-map-lives).

## Problem

A map was found only through `--home PATH` or `$KONVOLUT_HOME`. Without them every project used the
same single map in `~/.local/share/konvolut`. Two more problems followed from that:

- a second map created without a port in its settings got the default port 8765 and clashed with a
  map already running there;
- `konvolut migrate apply` gave a new map the first working directory seen in the old session as its
  project folder, and that can be a subfolder the session had moved into.

The decision: every project folder has a map of its own, kept outside the project, and found from
the folder the command runs in.

## Decisions and reasons

**1. Where a map lives.** In `~/.local/share/konvolut/<name>`, where the name is the absolute path of
the project folder with every character other than a Latin letter or digit replaced by `-`, without
`-` at the ends: `/p/myproject` has its map in `~/.local/share/konvolut/p-myproject`. A path with any
character other than Latin letters, digits, `/`, `.`, `_` and `-` (for example a space or a letter of
another alphabet), or a name longer than 40 characters, is cut to at most 31 characters and gets `-`
and 8 characters of a hash of the path, so the name stays unique and short: the map's tmux socket
path must fit the 104-byte limit macOS sets for socket paths. The root folder `/` has its map in
`root`. Keeping the data outside the project means git, builds and `git clean` never touch it.

**2. Which map a command uses.** `--home` (a folder used as it is), else `--project PATH` (the map of
that project folder), else `$KONVOLUT_HOME`, else the map of the current folder. `--home` and
`--project` together are refused. Only the exact folder counts; parent folders are not searched, so
the result is predictable, and a map made by mistake in a subfolder is one folder to delete. Topic
sessions, their hooks and the terminal are always given their map's folder explicitly, so they never
depend on the folder they run in.

**3. A map found from a project folder must belong to it.** Two paths can have the same name
(`/p/my.app` and `/p/my-app`). A map records its project folder (`workdir` in its `config.json`); a
map folder that belongs to another project is never used, and the command stops and says to use
`--home`. The path calculation itself checks nothing; the ownership check runs only on the map a
command actually uses, after every option is known, including `--home` or `--project` given after a
`migrate` command.

**4. No map yet means no action.** In a project folder that has no map yet, `status` says so, and the
commands that act on a map (`focus`, `move`, `stop`, `read`, the card commands and the others) refuse
until `init`, `start` or `migrate apply` creates one. Otherwise they would reach whatever map listens
on the default port. `migrate extract` and `migrate check` work without a map, because they have to
run before the `apply` that creates it.

**5. Ports.** A new map gets the first of 8765, 8775, 8785, ... that, together with the next port (its
terminal's), no other map in `~/.local/share/konvolut` uses and nothing listens on at that moment. An
existing map counts with its effective ports: `port`, or 8765 when its settings have none, and
`terminal_port`, or `port` + 1. The chosen port is written into the new map's `config.json`;
`$KONVOLUT_PORT` still overrides it for one run.

**6. A new map records its project.** A map found from a project folder always records that folder.
`konvolut init --workdir X` is the same as `konvolut --project X init` when neither `--home` nor
`$KONVOLUT_HOME` is set. `migrate apply --workdir X` on a map found from another project folder is an
error that asks for `--project X` or `--home`.

**7. Migrate's project folder.** A new map found from a project folder runs its sessions there. With
`--home` or `$KONVOLUT_HOME`, the default is the working directory, among those recorded in the old
session, whose Claude Code folder name equals the folder the session file lies in (Claude Code files
a session under the folder it was started in); else the first working directory; `--workdir` still
wins. The migrate skill now passes `--project PROJECT` in every command, and `--home` only when the
owner names a folder.

**8. `konvolut status`** names the map folder and its project folder.

**9. `konvolut install`** (an addition the same day). It makes `~/.local/bin/konvolut` a symbolic link
to the checkout's `bin/konvolut`. The command then works in any folder, and a `git pull` in the
checkout updates it; hooks keep calling the checkout's own path. A second run says it is already
installed. Anything else at that path (a file, a link to another checkout) is named and left alone.
When `~/.local/bin` is not on `PATH` (usual on macOS), it prints the line to add to the shell
profile; it never edits profiles. Removing it is `rm ~/.local/bin/konvolut`.

**10. Tests never touch real data.** The base folder is a module attribute the tests redirect to a
temporary folder; no test writes under the real `~/.local/share`.

## Moving an existing map

A map that already lives elsewhere (for example in a folder given with `--home`) can be moved to its
new place by hand:

- **while the map is stopped:** rename the folder to its new place (on the same filesystem a rename is
  atomic), then leave a symbolic link at the old path pointing to the new one. Absolute paths recorded
  earlier, in start-up texts that Claude Code keeps from a session's first start, in cards and notes,
  keep working through the link;
- **while the map is running:** do not move it. Create the new place as a symbolic link to the existing
  folder instead, and do the physical move only once the map is stopped. Between a rename and the new
  link, a hook of a running session can recreate parts of the old folder.

Before moving, check that the map's `config.json` names the project folder and that nothing exists at
the target yet; afterwards, `konvolut status` run in the project folder without `--home` should name
the moved map.

## Rejected options

- **Data inside the project folder.** Git, builds and `git clean` would see it.
- **Searching parent folders for a map.** Less predictable; the exact folder is enough.
- **`konvolut map-folder [PROJECT]`**, a command that prints a project's map folder for the migrate
  skill. Planned, then dropped after review: it bypassed the ownership check. `--project PATH` replaced
  it.
- **Handling an old single map in the base folder itself, and `XDG_DATA_HOME`.** Not needed while
  there are no released users.
- **pip or pipx packaging for `install`.** The page files would need package data, and every update a
  reinstall; a link to the checkout updates with `git pull`.
- **Editing shell profiles** to put `~/.local/bin` on `PATH`. The command prints the line instead.

## What review changed

The plan was reviewed before implementation; all five findings were accepted (the second and third
are listed together, as the second item):

- moving a running map can race with its hooks; a running map is not moved physically (see "Moving an
  existing map");
- a recorded project folder that differs from the folder the map was derived from, and the planned
  `map-folder` command, could bypass the ownership check; `map-folder` was dropped for a global
  `--project PATH`, with the rules in decisions 2, 6 and 7;
- the port choice must reserve each existing map's effective ports, also for settings without a port
  (decision 5);
- `migrate`'s own `--home` after the command was read only after the default map had already been
  resolved and checked; the ownership check now runs only on the map actually used (decision 3).

## Open items

- **Maps kept elsewhere with `--home` are not seen by the port choice.** If one clashes, give it
  another `port` in its `config.json`.
- **Two project paths with the same name** still need `--home` for the second one.
- **No `XDG_DATA_HOME`** and no automatic move of an old single map.
