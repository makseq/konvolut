# Mouse selection, typing and Shift+Enter in the embedded terminal

- **Status:** implemented.
- **Date:** 2026-11-30.
- **Commits on main:** `9a669ed` (Embedded terminal: a selection made scrolled up stays, "Text copied",
  Shift+Enter, typing returns to the end); `c6ca82e` (the session tabs) extended the typing rule's exemption
  to the tab keys.
- **Code:** `src/konvolut/desktop.py` (`COPY_BINDINGS`, `tmux_conf_text`, `fetch_ttyd_page`,
  `write_ttyd_page`, `tmux_takes_settings`, `ttyd_argv`, `start`), `src/konvolut/ttyd_page.js` (the
  script added to ttyd's page). Tests: `tests/test_terminal.py`. User-facing description: the
  user guide's terminal page, [Selecting and copying](../guide/terminal.md#selecting-and-copying) and
  [Shift+Enter and the page script](../guide/terminal.md#shiftenter-and-the-page-script).

## Problem

The embedded terminal shows each topic's session, which runs in a dedicated tmux server, through one
ttyd process (xterm.js in a web page) inside a frame of the map page. tmux owns the mouse there, so
that the wheel scrolls a session's history. Three complaints followed from tmux's and xterm.js's
defaults:

- After scrolling up, selecting text with the mouse threw the view back to the end and removed the
  highlight. tmux's own bindings copy on the release of the button and leave its scrolling mode
  (copy mode) at once.
- Nothing said that the selection had been copied.
- Shift+Enter, the line break in Claude Code's input, acted as Enter: xterm.js sends the same
  carriage return for both, and neither tmux nor the program can tell them apart afterwards.

## Decisions and reasons

**A selection is kept where it started.** One that starts while the view is already scrolled up
(a drag, a double click, a triple click) is copied and stays: same view, same highlight, copy mode
kept (`copy-pipe-no-clear`). One that starts at the end of the output ends as with tmux's own
bindings (copy, leave copy mode), even if the drag itself scrolled the view up. The first version
decided by the scroll position at the release; that was wrong, because tmux scrolls the view by
itself as soon as the pointer reaches the top row, and a selection "up to the top of the screen" then
left the pane in copy mode with the next typed line lost. So the drag that starts in the live view
marks the pane (a pane option), and the release reads and clears the mark.

**tmux's edge scrolling has to be stopped by hand.** A drag held on the first or the last row
scrolls line by line on a timer. tmux does not stop that timer on the release when copy mode stays
(its own bindings hide this, because leaving copy mode frees the timer). `stop-selection` and
`middle-line` after the copy freeze the selection and take tmux's cursor off the edge row, which
stops it. The cost is cosmetic: tmux's block cursor shows in the middle row afterwards.

**"Text copied" comes from tmux, not from the page.** With `set-clipboard external` tmux sends the
terminal a clipboard sequence (OSC 52) on every copy. The page script shows a small note for it and
does not write the clipboard itself: the clipboard program that tmux runs already has the text.
Only tmux's own form of the sequence counts (an empty selection field), so that a program inside the
terminal cannot make the note appear. Without a clipboard program the configuration says
`set-clipboard off`, and no note is shown for a copy that went nowhere.

**Shift+Enter sends a line feed.** That is Ctrl+J, Claude Code's line break for any terminal. In a
shell it accepts the line like Enter.

**Typing or pasting always goes to the program.** Keeping copy mode after a selection made the most
likely next step fail: a paste was dropped, and a typed line was taken as tmux's own commands (with
the default keys, Space pages down and the rest of the line, Enter included, reached the program:
in Claude Code a cut-off message). A warning in the README was judged not enough. So the page script
sends a key of its own (a tmux user key) before every key, every paste and every other text input;
in copy mode tmux binds it to "leave copy mode", elsewhere it is bound to nothing and reaches no
program. The same rule now covers typing after a plain wheel scroll, where a line was lost before
this change too. Consequences: Escape, q, Ctrl+C and PageUp pressed while the view is scrolled up go
to the program (as in an ordinary terminal); the map's Ctrl+Alt shortcuts and the tab keys (Ctrl+Tab,
Ctrl+Shift+Tab; added in `c6ca82e`) are exempt, so switching topics or tabs leaves a scrolled view where it
is.

**The script is added to ttyd's own page.** The map page cannot reach into the terminal frame
(another port is another origin), so the terminal page itself has to carry the script. `konvolut
start` gets ttyd's page from a throwaway ttyd on a free port, inserts the script before the end of
the body and starts the real ttyd with that page (`-I`). If any step fails, ttyd starts as before
without the script and one line says what is off. A tmux server that outlived its ttyd reads the new
configuration before the page is used: without it, it would hand the script's key to the programs.

## Rejected options

- **Leaving the terminal's mouse to the browser** (tmux `mouse off`): selection would behave like in
  any web page, but the wheel would no longer scroll a session's history, which lives in tmux.
- **Deciding by the scroll position at the release:** see above; a live selection that touches the
  top row is taken for a scrolled one.
- **`copy-mode -e` for a drag from the live view** (leave copy mode when a scroll reaches the end): a
  wheel turn during the drag ended copy mode in the middle of it and the selection was lost.
- **Remembering in the page when the key of its own is needed** (after a load, a wheel turn, a
  copy): the page cannot see whether the pane is in copy mode, nor whether what it sent arrived (a
  key pressed before the connection was open used up the one send). Sending it every time needs no
  state.
- **A catch-all key binding in tmux's copy mode:** it does not see the keys that copy mode binds
  itself (Space, Enter, letters with vi keys), which are exactly the ones that do harm.
- **Serving a changed copy of ttyd's page from the repository:** the page belongs to the installed
  ttyd version; fetching it at start keeps it that version's own.

## What review changed

Four rounds of independent acceptance in a browser (real mouse and key events, both tmux key
layouts) and six passes of code review. The main corrections:

- the runaway scroll after a release on the first or the last row (the timer, above);
- the false note for a program's own clipboard sequence;
- the live selection that reached the top row and stayed in copy mode (the mark, above);
- `-e` on the live drag losing the selection on a wheel turn;
- the typing rule itself, first as a README warning, then with remembered state, then stateless;
- the key of the page sent as "user input" cleared the browser's own selection before a copy (Cmd+C
  on a Mac): it is now sent without that flag;
- Escape followed at once by another key (keys piled up while the page was busy) reached tmux glued
  to that key's own key and gave the program a stray byte: Alt + the page's key is bound to Escape;
- start-up failures that stopped `konvolut start` instead of starting the terminal without the
  script (an unreadable script, a page that cannot be written, a throwaway ttyd that dies in the
  middle of its answer, a tmux that does not answer).

## Open items

- Not checked live: tmux 3.2 to 3.4 (only read in the source; 3.5a is what ran), macOS, Firefox, a
  real Claude Code session receiving Shift+Enter inside the map window (checked in parts: the page
  sends a line feed, and Claude Code inside tmux takes a line feed as a line break).
- Without the page script (the fallback), a selection made scrolled up still stays and keys go to
  tmux's scrolling until the view is scrolled down or q is pressed. Making the selection behave as
  before the change in that case would need a second set of bindings.
- A browser on Windows reports AltGr as Ctrl+Alt, which the script takes for a map shortcut: a
  character typed with AltGr while scrolled up does not return the view to the end. Windows is not a
  supported platform.
- A page file from an earlier start that cannot be deleted is still handed to ttyd although start
  says the script is off.
- A selection that starts scrolled up and is dragged down to the very end of the output leaves copy
  mode on the release (the text is copied; at the end the terminal always returns to the input).
- With the default (emacs) key layout, a highlight that ends in the first column shows one character
  more than was copied (tmux's drawing).
