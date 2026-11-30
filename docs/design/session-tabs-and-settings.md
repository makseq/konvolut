# Session tabs above the terminal, and the settings panel

- **Status:** the session tabs are implemented; the settings panel is not built yet.
- **Date:** 2026-11-30.
- **Commits** (made on the branch `canvas-round3`): "Tabs of the open sessions above the terminal, switched
  with Ctrl+Tab and Ctrl+Alt+digit" (the tabs, the server's order of open sessions, this record).
- **Code:** `src/konvolut/terminal.py` (`TmuxTerminal.tabs`: the order of the sessions),
  `src/konvolut/server.py` (`open` and `open_in_order` in the state answer), `src/konvolut/ttyd_page.js` (the
  tab keys typed in a terminal), `src/konvolut/web/js/components/TerminalPane.js` (the bar, a press on a tab,
  the messages of the frames), `src/konvolut/web/js/keys.js` (the tab keys on the page),
  `src/konvolut/web/style.css` (`.term-tabs`). Tests: `tests/test_terminal.py` (the order, against a real
  tmux), `tests/test_server.py` (the state answer). The page was checked with scripted headless Chromium on a
  throwaway copy of a map, outside the test suite. User-facing description: the README, "The map window with
  the terminal" and the keys paragraph.

## Problem

With the terminal in the map window, the only way to another topic's session was the map: a click on a dot,
the arrow keys, or Ctrl+Alt+arrows in the terminal, all of which go by the map's geometry. The owner asked
for tabs of the open sessions above the terminal, in the style of a generated mock-up he liked (plain words on
a bar, the active one underlined), with Ctrl+Tab and Ctrl+Shift+Tab for the next and the previous tab and
Ctrl+Alt+digit for the tab at that place, and for Konvolut's header to be exactly as high as that bar.

## Decisions and reasons

**Tabs in the order the sessions were opened.** A new session adds a tab at the end, so tabs do not jump
around as sessions open. The order comes from tmux: its listing is sorted by name, but every session it makes
gets an id (`$` and a number) one higher than the last, so the server asks for the id in the same listing and
sorts by its number. tmux's creation time has whole seconds only, and two sessions often start within one;
the launch times the server could remember are lost when the map server restarts, while the ids live as
long as the tmux server, which keeps the sessions across restarts of the map. A session that was closed and
opened again gets a new id and moves to the end. The state answer keeps that order in `open` (it used to sort
the names) and says so with `open_in_order`. A page newer than its server (before the map is restarted) gets
names in alphabetical order and no flag: it then keeps each tab where it first saw it and adds new ones at the
end, so at least nothing jumps while the page stays open.

**The bar is part of the pane's fixed parts.** The terminal pane must never make, move or re-address a frame
(each of those reloads the terminal and loses the keyboard), so Preact draws only fixed parts and the frames
are managed by hand inside an empty box. The bar is one more fixed part, drawn before the box; the frames and
the pane's line of text now sit in a box under the bar. The bar is `--bar-h` high (40 px, its bottom border
included), the same custom property as the header's, so the two bars' top and bottom edges line up across the
window and the divider between them is not shifted.

**The look follows the page's scheme, not the terminal's.** The pane under the bar stays dark in both schemes,
but the bar is the left half of the window's top row, next to the header: it takes the header's surface and
rule colours (light or dark with the page), the topic's colour as a small dot, its short name in the
secondary ink, and the current topic's name in full ink with a 2 px underline in the accent colour. Plain
words, no boxes, no close buttons. All tabs have the same weight, so switching does not shift them. Tabs that
do not fit scroll sideways without a scrollbar (the mouse wheel moves them), and the current topic's tab is
brought into view when it changes, not on every poll, so a bar moved by hand stays where it was. Each tab's
tooltip gives the topic's full name, its Ctrl+Alt+digit (the first nine) and the Ctrl+Tab keys.

**A press on a tab works like a press on the dot, and the keyboard goes into the terminal.** The tab makes its
topic current with the same call as the map. The tab takes no focus itself (the press is cancelled before the
browser moves the focus, and the tabs are out of the Tab order): a focused button inside the terminal pane
would be a third place the pane's focus rules do not know. The keyboard is then moved into the topic's
terminal as Ctrl+Alt+Space moves it, unless it is already in that topic's frame (a press on the current tab
while typing in it reloads nothing).

**The keys work wherever the keyboard is, and leave it on its side.** On the page, keys.js handles them before
everything but the new-topic form, which is modal and keeps every key while it is open. Inside a terminal
frame the page never sees a key, so the script added to ttyd's page catches them in xterm.js's key handler,
posts one message per key press to the map page (`{konvolut: 'tab', step: 1 or -1}` or `{konvolut: 'tab',
index: n}`) and lets the terminal send nothing (xterm.js would send a Tab for Ctrl+Tab and a back-tab for
Ctrl+Shift+Tab). The page takes such a message only from the frame that shows, only in these shapes, and not
while the new-topic form is open. The script's other key listener, which sends tmux the key that leaves its
history view before every typed key, skips the tab keys as it skips the Ctrl+Alt keys: switching tabs must
leave a terminal scrolled up where it was. Ctrl+Alt+digit is bound to nothing in tmux. A key switches the
topic as an arrow key does: with the keyboard on the map it stays there, in the terminal it follows into the
new topic's terminal. A key held down does not pile up requests (the same limit as the arrows).

**Ctrl+Tab and the browser.** Chrome keeps Ctrl+Tab and Ctrl+Shift+Tab for itself in an ordinary browser
window, and the page never sees them there. The window `konvolut start` opens is an app window, where Chrome
reserves no keys, so the map gets them. Ctrl+Alt+digit works in both.

## Rejected options

- Sorting by name (what the server did): a new session would land in the middle and shift the others.
- tmux's creation time: whole seconds only, so two sessions opened within one second have no order.
- Tabs that take the keyboard, or a press that leaves it on the tab: the pane's focus rules decide only
  between the page outside the pane and its frames.
- Close buttons on the tabs: a session ends when its program ends; closing is not part of this request.
- A visible scrollbar: it would take height from a 40 px bar or cover the underline.

## What review changed

The plan review (Codex) moved the order to the server's tmux listing (the ids, with tests for sessions opened
in reverse alphabetical order, several within one second, after a restart of the map server, and a session
closed and opened again), kept the page's first-seen order only for an older server, and fixed the key rules:
the new-topic form's guard first, messages only from the frame that shows, and the tab keys left out of the
key that leaves tmux's history view.

## How it was checked

On a throwaway copy of a map with 4, 9 and 14 sessions, whose sessions ran a recorder of every byte they
received instead of Claude: the tabs appear in the order the sessions were opened and keep it after the map
server restarts; a session closed and opened again moves to the end; a click puts the keyboard into the
terminal (a typed letter arrives); Ctrl+Tab, Ctrl+Shift+Tab and Ctrl+Alt+1 to 4 switch and wrap with the
keyboard on the map and inside a terminal frame, the terminals receive nothing and panes scrolled up stay
scrolled up (a plain Tab, as a control, arrives and ends that view); with the new-topic form open nothing
switches; messages of another shape, from a hidden frame or from the page itself are ignored; the bar's edges
match the header's at 0 and 40 px at several divider positions, in the light and the dark scheme; the kitty
layout draws no bar and leaves the keys alone.

## Open items

- Ctrl+Tab in the map's app window is believed to reach the page (Chromium reserves no keys in app windows);
  synthesised key events cannot show that, so it is for the owner to try on the live map.
- The settings panel (the gear in the header) is the next step of the same round and is described here once
  it is built.
