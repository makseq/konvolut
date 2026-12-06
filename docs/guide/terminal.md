[Konvolut](../../README.md) / [Documentation](../README.md) / The terminal

# The terminal

This page covers the terminal where the topic sessions run: choosing its kind, the terminal in the map
window with its tabs, keys and settings, the time shown above each message, copying text, and how it is
protected.

## Choosing the terminal

`"terminal"` in the map's `config.json` (or `$KONVOLUT_TERMINAL`) says where the topic sessions run:

- **`"embedded"`** (the default): the terminal in the map window. Every topic session is a tmux session on
  a tmux server of the map's own (a socket in `run/`). One ttyd process serves them to the map window; the
  window shows the current topic's terminal on the left and the map and card on the right.
- **`"kitty"`**: a dedicated kitty window with one tab per topic, next to a browser window with the map,
  arranged by i3 when it runs.

To change it, stop the map first: `konvolut stop`, edit `config.json`, `konvolut start`. `konvolut start`
refuses while the terminal of the other kind still runs, as its sessions would otherwise run twice.

With the kitty terminal:

- `konvolut start` opens the kitty window, whose first tab is the map's default topic, and the map in a
  browser window.
- With i3, the two open side by side on a free workspace; set `KONVOLUT_KEEP_WORKSPACE=1` to stay on the
  current workspace.
- In kitty, Ctrl+Alt+arrows switch topics and Ctrl+Alt+N opens the new-topic form in the map window, also
  in other keyboard layouts.
- There is no gear and no settings panel: the settings are for the terminal in the map window only.

## The map window with the terminal

The terminal takes the full height on the left; the header, the map and the card are on the right.

- **Drag the bar between them** to change the widths.
- **"Hide" (or M)** hides Konvolut, giving the terminal the whole window. The bar then shows a button that
  brings Konvolut back; Ctrl+Alt+Space in the terminal does too.
- The browser remembers both.

## Session tabs

Above the terminal, a bar as high as Konvolut's header holds a tab for every open session, with the
topic's colour and short name.

- **Order**: the order the sessions were opened in. A new one is added at the end; one that was closed and
  opened again moves to the end.
- The current topic's tab is underlined. Tabs that do not fit scroll sideways (the mouse wheel moves them).
- **Clicking a tab** makes its topic current, as clicking its dot does, and puts the keyboard into its
  terminal.
- **Ctrl+Tab and Ctrl+Shift+Tab** go to the next and the previous tab (round at the ends), **Ctrl+Alt+1 to
  Ctrl+Alt+9** to the tab at that place. They work with the keyboard on the map or in the terminal (the
  terminal gets nothing of them), and they leave the keyboard on its side.
- Chrome keeps Ctrl+Tab for itself in an ordinary browser window; in the map's own window (the Chrome app
  window `konvolut start` opens) the map gets it.

## Moving the keyboard

- Clicking a dot (or the key cap beside one) makes its topic current and puts the keyboard into its
  terminal, as clicking its tab does. The arrow keys on the map keep the keyboard on the map; a click on
  an empty spot of the map gives the map the keyboard.
- **Ctrl+Alt+arrows** in the terminal switch topics and keep the keyboard in the terminal: it goes into the
  new topic's terminal.
- **Ctrl+Alt+N** in the terminal opens the new-topic form with the keyboard in its name field; when the
  form closes, the keyboard goes back to the terminal.
- **Ctrl+Alt+Space** moves the keyboard from the terminal to the map (showing Konvolut if it was hidden; to
  the card while the card takes the map's place) and from the map to the terminal.
- **Ctrl+F** in the terminal opens the search over the conversations, also while Konvolut is hidden; when it
  closes, the keyboard goes back to the terminal.
- When the current topic has no session yet, the terminal side says so; click its dot to start it.

## Settings

The gear at the right of the header, next to the colour scheme switch, opens the settings.

- **Opening and closing**: the map and the card slide out to the left and the settings come in, in their
  place; the gear again, or Esc, brings them back. The header and the terminal stay.
- **Keys while they show**: the map's keys do nothing, except N (a new topic) and M (hide Konvolut);
  Ctrl+Alt+Space in the terminal closes them and gives the keyboard to the map.

So far the settings hold the terminal's look:

- **A colour theme**: ttyd's own (the look the terminal had before), Solarized Dark, Solarized Light,
  Dracula, Nord and Gruvbox Dark, each shown as a small terminal in its colours.
- **A background** over the theme's: the theme's own, a few presets, or any colour. The tabs above the
  terminal take it too.
- **A font**: those of JetBrains Mono, DejaVu Sans Mono, Menlo, Consolas, Ubuntu Mono, Fira Code, Source
  Code Pro, Cascadia Code, Liberation Mono and Noto Sans Mono that the computer has, and the system's
  monospace font.
- **The size** (11 to 24 px) and **the line height** (1.0 to 1.6).
- **"Reset to defaults"**.

How a change spreads:

- The terminal on the left shows each change at once, every open session's terminal takes it, and a
  terminal opened later starts with it.
- The settings are kept for every map on the computer, in `~/.local/share/konvolut/settings.json` (see
  [settings.json](files-and-configuration.md#settingsjson)): a change made in one map window reaches the
  others within a second, and a restarted terminal starts with them.
- A map can have a colour theme of its own in its `config.json`; it is used while no theme is chosen here
  (see [Terminal options](files-and-configuration.md#terminal-options)).

The gear is not shown with the kitty terminal, nor while the map server is older than the page (see
[Updating](install.md#updating)).

## How the terminal behaves

- **Switching is instant.** Each topic's terminal is loaded once and kept, so switching topics on the map
  is instant.
- **Giving it the keyboard reloads it.** When the keyboard has to go into a terminal that is already
  loaded (clicking a dot or a tab, Ctrl+Alt+arrows, Ctrl+Alt+Space, closing the form), that terminal is
  loaded again. This takes a
  fraction of a second and loses nothing (tmux keeps the screen): the browser does not let the map page
  put the keyboard back into a terminal that lost it.
- **The terminal's own keys go through tmux.** Keys typed in the terminal do not reach the map page,
  except the tab keys and Ctrl+F, which the page script passes on (see
  [Shift+Enter and the page script](#shiftenter-and-the-page-script)). So the terminal's other keys are
  tmux key bindings that call `konvolut move`, `konvolut new-form` and `konvolut focus-map`.
- **Ctrl+F belongs to Konvolut.** In the terminal of the map window, Ctrl+F opens the map's search (see
  [Search](using-the-map.md#search)); when the search closes, the keyboard goes back to the terminal. Claude
  Code does not get the key, so its own uses of Ctrl+F are lost there: moving the cursor one character right
  in its input box (the right arrow key does the same), paging down in its transcript view (Ctrl+O), and
  finding in its agents view. With the kitty terminal, Ctrl+F stays Claude Code's.
- **No tmux prefix key.** tmux's own prefix key (Ctrl+B) is turned off, so it reaches the program in the
  terminal.
- **A new session waits for its terminal.** A new session waits up to five seconds for its terminal to
  appear in the window before Claude Code starts, so that it starts at the right size and draws its first
  screen once.

## The time of each message

In a topic session, a green line with the date and time, such as `> 2026-10-12 23:10:20`, stands above each of
your messages and above the start of each of the agent's replies, in the computer's own time zone. It is the
time Claude Code recorded for the message in the session's file, so a session that is opened again shows
when each message was written, not when it was opened; a message that has just arrived shows the moment it
appeared. In a long session the times may fill in a second or two after the messages show.

It works the same in the map window and in kitty. It needs Claude Code 2.1.292 or newer: it is drawn by the
Claude Code mod that Konvolut gives each session, in a session Konvolut started after the update (an open
session gets it when it is started again). Claude Code's own detailed view (Ctrl+O) adds its own short time
and model name next to a reply; the green line stays above it.

## Selecting and copying

The mouse in the terminal belongs to tmux, so that the wheel scrolls a session's history.

- **Selecting copies.** Text selected with the mouse (a drag, a double click for a word, a triple click for
  a line) is copied to the system clipboard when the button is released, and a small "Text copied" note
  shows for a moment at the bottom of the terminal. Nothing more is needed.
- **A selection at the end of the output** ends there: the highlight goes away and what you type goes to
  the program (a drag that ran up into the history jumps back down).
- **A selection made after scrolling up** into the history stays: the view stays where it is, and the
  highlight stays until you type or paste, or until a plain click removes it.
- **Typing or pasting always goes to the program**: a view scrolled up into the history first returns to
  the end. (Without the page script described below, keys go to tmux's scrolling while the view is
  scrolled up: scroll down to the end or press q first.)
- **Pasting**: Ctrl+Shift+V (Cmd+V on a Mac). The right button opens the browser's own menu.

tmux hands the text to a clipboard program found when the map starts: `pbcopy` on macOS (part of the
system), `xclip` or `xsel` on Linux with X11, `wl-copy` on Linux with Wayland. On Linux without any of
them, hold Shift while selecting: the browser then selects by itself and copies what it shows (no note is
shown then).

## Shift+Enter and the page script

**Shift+Enter starts a new line** in Claude Code's input, as in kitty: the terminal sends Ctrl+J for it,
Claude Code's line break for any terminal (Alt+Enter works too). In a shell it acts like Enter.

Several things come from a small script that `konvolut start` adds to ttyd's own page:

- the "Text copied" note;
- Shift+Enter;
- the return to the end of the output before typing;
- the tab keys and Ctrl+F typed in the terminal;
- the hidden scrollbar of the terminal;
- a change of its look while it runs.

If `konvolut start` cannot read ttyd's page, the terminal starts without them and `konvolut start` says
so. An empty scrollbar then shows at the terminal's right edge, partly under the last column, and a change
of the look shows only once the map is restarted.

## Access protection

A terminal in a web page means: whoever can talk to ttyd and get a session can run commands as you.

What protects it:

- **Only this computer can connect.** ttyd and the map server listen on 127.0.0.1 only: other computers
  cannot connect.
- **A token in every terminal address.** Every terminal address carries a random token that
  `konvolut start` makes for each run of ttyd and keeps in `run/terminal.token` (readable by you only).
  ttyd runs `konvolut term-attach TOPIC TOKEN` for each terminal; it refuses unless the token matches and
  the topic has a session, and then attaches to exactly that topic's tmux session.
- **The token comes only from the map server**, which refuses requests addressed to another host name or
  sent by a page of another site. This is what stops DNS rebinding (a web page of another site that makes
  its host name point to 127.0.0.1): ttyd's own origin check compares the page's host with the host it was
  asked for, which match in that attack, so without the token such a page could open a terminal.
- **No framing by other sites.** The map server forbids other pages to show the map in a frame of their
  own (X-Frame-Options and Content-Security-Policy headers): a page of another site could otherwise hide
  the map, with its terminal, under its own text and take the keys you type there.

What it does not protect against:

- **Other programs and other users on the same computer.** They can connect to 127.0.0.1 like the browser
  does, ask the map server for the token and open a terminal (the map server itself has never had a
  password).
- **Browser extensions** that can read pages on 127.0.0.1 can see the token too.
- **The process list and the console.** The token is visible for a moment in the process list while a
  terminal connects, and ttyd's page writes it to the browser console of each frame.
- **A window title.** A page that reaches ttyd through DNS rebinding cannot open a terminal, but ttyd
  sends it a window title before the token is checked, and that title names the computer and the path of
  the konvolut program.

Use the embedded terminal on a computer that only you use, or choose kitty.
