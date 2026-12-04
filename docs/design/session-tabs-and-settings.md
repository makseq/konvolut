# Session tabs above the terminal, and the settings panel

- **Status:** implemented: the session tabs, and the settings panel with the terminal's look.
- **Date:** 2026-11-30 to 2026-12-01.
- **Commits on main:** `de40ded` (the tabs, the server's order of open sessions, this record) and `8634254`
  (the panel, the settings file, the terminal page's part, the second half of this record), made on the branch
  `canvas-round3` together with `89ba7e4` (a press anywhere on the tab bar leaves the keyboard where it was,
  and the bar is out of the Tab order), `ac9dc95` (a stepper at its end and Reset with nothing kept are marked
  unavailable instead of disabled, so they keep the keyboard), `e0d4d26` (a map's own terminal options are read
  as numbers, its theme becomes the default palette, a huge number is just a bad value) and `defce96` (that
  palette is sent only in the form the terminal frames take), all merged in `4b6e73d`; later `a0a5847` (the
  tab bar takes the terminal's colours, and the Background setting).
- **Code:** `src/konvolut/terminal.py` (`TmuxTerminal.tabs`: the order of the sessions),
  `src/konvolut/server.py` (`open` and `open_in_order` in the state answer), `src/konvolut/ttyd_page.js` (the
  tab keys typed in a terminal), `src/konvolut/web/js/components/TerminalPane.js` (the bar, a press on a tab,
  the messages of the frames), `src/konvolut/web/js/keys.js` (the tab keys on the page),
  `src/konvolut/web/style.css` (`.term-tabs`). Tests: `tests/test_terminal.py` (the order, against a real
  tmux), `tests/test_server.py` (the state answer). The page was checked with scripted headless Chromium on a
  throwaway copy of a map, outside the test suite. User-facing description: the user guide,
  [The map window with the terminal](../guide/terminal.md#the-map-window-with-the-terminal) and
  [Session tabs](../guide/terminal.md#session-tabs), and the keys in
  [Moving around the map](../guide/using-the-map.md#moving-around-the-map).
- **Code of the settings panel:** `src/konvolut/settings.py` (the file, its checks, the options a ttyd started
  now gets), `src/konvolut/web/terminal-themes.json` (the palettes), `src/konvolut/server.py` (`settings` in
  the state answer, `POST /api/settings`), `src/konvolut/desktop.py` (`ttyd_argv`), `src/konvolut/config.py`
  (`settings_path`, `$KONVOLUT_SETTINGS`), `src/konvolut/ttyd_page.js` (the look in a running terminal),
  `src/konvolut/web/js/settings.js`, `js/look.js`, `js/components/SettingsPanel.js`, and small parts of
  `Header.js`, `App.js`, `TerminalPane.js`, `keys.js`, `api.js` and `style.css`. Tests: `tests/test_settings.py`
  (with `tests/js/look_test.mjs` and `tests/js/ttyd_page_test.mjs`, run by node). User-facing description: the
  user guide, [Settings](../guide/terminal.md#settings) on its terminal page, and
  [Terminal options](../guide/files-and-configuration.md#terminal-options) and
  [settings.json](../guide/files-and-configuration.md#settingsjson).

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

**The look is the terminal's.** At first the bar took the header's surface and rule colours (light or dark
with the page); the owner then asked for the bar in the terminal's colours, so it now has the terminal's
background and text colour (the theme and the background chosen in the settings panel, below), whichever
scheme the page has, with a faint rule under it. Each tab shows the topic's colour as a small dot and its short
name dimmed, and the current topic's name in the terminal's text colour with a 2 px underline in the accent
colour. Plain
words, no boxes, no close buttons. All tabs have the same weight, so switching does not shift them. Tabs that
do not fit scroll sideways without a scrollbar (the mouse wheel moves them), and the current topic's tab is
brought into view when it changes, not on every poll, so a bar moved by hand stays where it was. Each tab's
tooltip gives the topic's full name, its Ctrl+Alt+digit (the first nine) and the Ctrl+Tab keys.

**A press on a tab works like a press on the dot, and the keyboard goes into the terminal.** The tab makes its
topic current with the same call as the map. Neither a tab nor the bar takes the focus itself: a press
anywhere on the bar is cancelled before the browser moves the focus, and neither is in the Tab order (Chrome
lets Tab stop at a box that scrolls and holds nothing focusable, which the bar is when its tabs do not fit). A
focused element inside the terminal pane would be a third place the pane's focus rules do not know, and
without the cancel a press beside the tabs would move the keyboard to the page's body, where typed letters
reach no terminal and the arrows move the map. So a press beside the tabs leaves the keyboard where it was,
in the terminal or on the page. After a press on a tab the keyboard is moved into the topic's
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
new topic's terminal. A key held down does not pile up requests (the same limit as the arrows). Without the
page script (when `konvolut start` cannot prepare it; see [terminal-selection.md](terminal-selection.md)),
the tab keys typed in a terminal reach the program in it and switch nothing, and a change of the look reaches
running terminals only after the map is restarted.

**Ctrl+Tab and the browser.** Chrome keeps Ctrl+Tab and Ctrl+Shift+Tab for itself in an ordinary browser
window, and the page never sees them there. When `konvolut start` finds Google Chrome (`google-chrome` on the
PATH, or Chrome in its usual macOS place when Firefox is not installed), it opens the map as a Chrome app
window, where Chrome reserves no keys, so the map gets them. Otherwise it opens Firefox in an ordinary window,
or hands the address to the system's default browser, and whether Ctrl+Tab reaches the page there depends on
that browser; Chromium is not looked for. Ctrl+Alt+digit works in both kinds of Chrome window.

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
layout draws no bar and leaves the keys alone. The acceptance pass found that a press beside the tabs or on
the bar's padding took the keyboard out of the terminal, and that the bar was a Tab stop with a focus ring;
after the fix, presses on the empty part of the bar, its padding at both ends and its bottom rule leave the
keyboard in the terminal (the letters typed next and an arrow key arrive there) or on the map, a press on a
tab still puts it into that tab's terminal, and Tab goes past the bar.

# The settings panel

## Problem

The owner asked for a gear in the header for Konvolut's own settings: pressed, the map and the card slide away
to the left and a tidy settings panel slides in in their place; pressed again, they come back. Its first
content: the terminal's colour theme and fonts. Until then the terminal's look was fixed by ttyd's own theme
and by `terminal_options` in each map's `config.json`, read only when the terminal started.

## Decisions and reasons

**One file for all maps.** The look of the terminal is a matter of taste, not of a project, so it is kept once
for the computer: `settings.json` in the folder of all maps (`~/.local/share/konvolut`), or the file
`$KONVOLUT_SETTINGS` names (the tests and throwaway servers set it, so they never touch the real one). Its
content is `{"terminal": {"theme", "background", "fontFamily", "fontSize", "lineHeight"}}`, every key optional
(`background` came later, see "Later: a background of its own"). Reading drops unknown keys and bad values (a
theme that does not exist, a background that is not `#rrggbb`, a size outside 11 to 24, a line height outside
1.0 to 1.6, a family name with anything but letters, digits, spaces, dots, dashes and underscores). Every map
server reads it again when it changed and gives it to its page in the state answer, with the defaults (what
the map's own `terminal_options` and ttyd's theme give: numbers as numbers, since ttyd also takes `"17"`, and
a `theme` set there as `palette`, which the terminal shows while no theme is chosen and after Reset: only what
a terminal frame takes, the known keys with #hex colours, and none without a background and a text colour), so
a change made in one map window reaches the other maps' windows with their next poll. A number in the file is
checked as it is: a huge integer is a bad value, never a float overflow that would fail every map's state
answer. `POST /api/settings` takes the whole `terminal` object, refuses a bad value and writes the file in one
step (a temporary file renamed over it).

**The page sends a theme's name, never its colours.** The palettes are kept once, in
`web/terminal-themes.json`, which the page fetches, the map server uses for the default theme and to check
theme ids, and `konvolut start` reads for the ttyd it starts (`ttyd_argv` gives the kept look as ttyd's client
options, the theme as JSON, over `terminal_options`). The presets: ttyd's own theme (the look the terminal
had, copied from ttyd 1.7.7's source), Solarized Dark and Solarized Light (the light one), Dracula, Nord and
Gruvbox Dark, each with the published values of its source, named in the file; all under the MIT licence. A
cursor colour a source does not name is the text colour.

**The real terminal is the preview.** Every change is sent at once to every terminal frame, those under the
current one too, as a message (`{konvolut: 'terminal-options', options}`) to the frame's origin. The script
added to ttyd's page takes it only from the map page and only with known keys and good values, sets them on
the terminal and fits it again after a font change, and paints the few pixels round the terminal's grid with
the theme's background; the pane under the frames takes it too. ttyd sets its own start options every time
its socket connects (a frame made, loaded again whenever the keyboard has to go into it, or reconnected), so
the script watches ttyd's socket for the message that carries them and then tells the map page
(`{konvolut: 'terminal-ready'}`), which answers with the latest look. A terminal opened later, after a reload
of the page or after a reconnection, so always ends with the owner's choice; until the map is restarted, ttyd
still starts each terminal with the look it was started with, which shows for a few hundredths of a second.

**Saves one at a time, the page's edit wins.** A save on its way holds back newer edits; when it is answered,
only the latest one is sent. The page counts its edits and the answers of its saves: a poll answer sent
before the latest of them (it may have read the file before the save) or while a save is on its way never
replaces what the page shows. Between two map windows the last save wins.

**The map stays where it is.** The panel shares the map's and the card's place; they slide out by a
transform and stay drawn at their size, so the map is not laid out anew, and are out of reach (`inert`,
hidden from screen readers) while the panel shows; the panel is out of reach while hidden. The slide takes
0.2 s, none with reduced motion. Opening puts the keyboard on the panel's first control (the chosen theme),
closing gives it back to where it was. Every way that gives the keyboard to the map (Ctrl+Alt+Space in the
terminal) closes the panel first. The map's keys do nothing meanwhile, except N (a new topic) and M (hide
Konvolut); "Hide map" is kept as it was when the panel closes, and Konvolut hidden while the panel shows
comes back with it.

**The keyboard keeps its place in the panel.** A button that can do nothing now (a stepper at the end of its
range, "Reset to defaults" with nothing kept) is greyed and marked unavailable for screen readers
(`aria-disabled`) rather than disabled, and a press on it does nothing: a disabled button loses the keyboard,
which falls to the page's body, and the next Tab starts again from the top of the page.

**Only with the terminal in the window.** The panel's only settings are those of that terminal, so neither the
gear nor the panel is drawn with the kitty terminal, nor with a map server older than the page (no settings in
its state answer).

**Fonts that are there.** A list of common monospace families is offered, each written in its own face, and
only those the browser has: each is measured on a canvas against the system's monospace font and against a
serif font (a family that is missing falls back and changes neither width). The system's monospace is
always listed. The font marked when none is kept is the first family of the default list the browser has.

## Rejected options

- "Match the page" (a theme that follows the page's light or dark scheme): not asked for this round.
- The look given to a frame in its address (ttyd reads options from the address too): ttyd reads numbers from
  it as whole numbers, so a line height of 1.2 would arrive as 1, and the address would change with every
  edit.
- A setting per map: the look is the owner's, not a project's.
- The palettes copied into the Python code: two copies would drift apart.

## What review changed

The plan review (Codex) made the readiness message come after ttyd has set its own start options and on every
connection, with the page sending the look again each time (instead of once when a frame loads); made saves
go one at a time with the local edit counter; made the map and the card stay mounted but out of reach while
the panel shows, with every way to the map closing the panel first; replaced a font check the browser answers
for any name with the measurement; and dropped "Match the page".

A review of the built code then found two defects, both fixed. A map's `terminal_options` given as text
(`"17"`, `"1.2"`, which ttyd takes) reached the page as text, which broke the page's drawing (the hidden panel
failed on it) and made the size stepper jump; such defaults are now sent and read as numbers, a theme set
there becomes the defaults' palette instead of being overwritten by ttyd's, and a huge integer in the file or
in a save is just a bad value instead of an overflow that failed every map's state answer (`e0d4d26`). That
palette was then sent even when a terminal frame refuses it (colours not in #hex, or no text colour), so Reset
left the chosen theme on screen; it is now sent only with the keys and #hex colours a frame takes, and never
without a background and a text colour (`defce96`).

## How it was checked

On a throwaway copy of a map with four open sessions (their programs printing the 16 colours and a few lines
of text): the gear opens and closes the panel with the slide; Dracula, Solarized Light, Nord, Gruvbox Dark and
Solarized Dark, a font, the sizes 13 and 18 and a line height of 1.3 change the terminal at once, and the
hidden terminals too (switching tabs shows them changed); after a reload of the page the look stays (ttyd's
start look shows for less than a tenth of a second); after a restart of the map server and ttyd, ttyd starts
with the kept look; a session opened after a change has it; a terminal whose connection was closed and opened
again keeps it; two and three quick size clicks, each save held back for 0.4 s, end with the last one in the
file, the middle one never sent; a poll answer held back for 1.5 s does not undo an edit; another window's save
reaches the page and its terminals within a second; "Reset to defaults" brings back ttyd's look and the map's
font and size; Ctrl+Alt+Space in a terminal with the panel open shows the map with the keyboard on it; Esc
closes and gives the keyboard back to the gear; with "Hide map" the card still takes the whole height after
the panel closes, and Konvolut hidden (M) while the panel shows comes back with the panel; Tab never reaches the map or the card while the panel shows, nor the panel while it is
hidden; light and dark page; a side 600 px wide; a state answer without settings draws no gear and logs no
error; the kitty layout draws neither. The node tests check the script of the terminal page in a stand-in page
and the order of the saves. The acceptance pass found that the keyboard fell to the page's body after Enter on
"Reset to defaults" and when a stepper reached its end; after the fix it stays on that button (with its focus
ring, in the light and the dark scheme), a further press by key or mouse changes nothing and saves nothing,
and Tab goes on to the next control.

## Open items

- Ctrl+Tab in the map's app window is believed to reach the page (Chromium reserves no keys in app windows);
  synthesised key events cannot show that, so it is for the owner to try on the live map.
- Until a map is restarted after a change of the look, each terminal shows ttyd's start look for a moment when
  it is loaded, together with ttyd's size note (columns x rows) when the font differs. A restart of the map
  (its server and ttyd) makes the kept look ttyd's start look.
- A theme's colours that its source sets equal to the background (Gruvbox Dark's black, Solarized Dark's bright
  black, Solarized Light's bright white) do not show on it; that is the palette as published.
- A browser on Windows reports AltGr as Ctrl+Alt, so AltGr+1 to AltGr+9 switches tabs instead of typing its
  character (on a German layout, for example, `{`, `[` and `]`), in a terminal frame and in the page's own
  text fields alike, because the page handles the tab keys before it checks for a field. Windows is not a
  supported platform.

## Later: a background of its own

The owner asked for the terminal's background as a separate setting. The settings panel has a "Background"
row under the colour themes: the theme's own (no key kept), six presets, and any colour through the browser's
colour field. The choice is kept as `"background": "#rrggbb"` in the shared settings file and replaces only the
background of whichever theme the terminal has (the chosen one, the map's own palette, or the default); the
theme's other colours stay. A ttyd started later gets the theme with that background. The tab bar above the
terminal takes the same background.

