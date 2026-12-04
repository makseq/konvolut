# The card in tabs, the new look and the map's marks and links

- **Status:** implemented.
- **Date:** 2026-11-30.
- **Commits on main** (made on the branch `canvas-design`): `a67597b` (card items stamped with the local time to
  the second), `6421c35` (the card in tabs: Debts, Conclusions, Conversation, Settings), `d87f9ba` (a calmer
  look and an Auto, Light or Dark colour switch), `f273897` (marks outside the dots, links in straight runs
  with rounded corners), `03902f0` (a colour of its own for a topic). Fixes after the implementation review:
  `870e1d1` (a change's answer no longer keeps a removed link on the card), `5446660` (links at a crowded
  side stay within their dot), `2fea5af` (a failed colour choice gives back the confirmed colour),
  `def8d87` (every item stamp shown as stored), `41fbbc0` (the migration texts name the Conversation tab).
  Later on main: `5558657` (the links of close dots are drawn, unless one almost touches the current topic's
  halo), `ea608fa` (a working agent's turning ring, a wave round the reply dot and the "?", the unread-notes
  diamond off the map), `f20a1fb` (dots snap to a grid of 20 canvas units), `7b1749b` (one line per neighbour,
  in 45-degree runs routed by a small search), `12329ae` (card items with a quiet head line, paths set apart,
  an asterisk after the title), `33755d4` (link rows on two lines, the link form's choosers), `5f73d74` (the
  bar between the map and the card, a grip on both bars), `c7e776b` (elbows and detours), `10e17c1` (the mode
  button and Link wrap together, the topic list at least 320 px wide), `516ec0a` (a lighter wave on the dark
  map), `a441362` (the box round a path keeps 2 px at its sides), `80180df` (a long topic list keeps its
  scroll place), `6d0d54e` (no corner or colour change in another topic's label, a near-45-degree link drawn
  straight), `c428baa` (the lists newest first), `04853a2` (the header 40 px high), `4b2920b` (two dots in one
  row or column of the grid joined by a straight line), `13c8b9d` (a port given back no longer counts in the
  reach of its side's ports).
- **Code:** `src/konvolut/web/` (`style.css`; `js/theme.js`, `js/store.js`, `js/api.js`, `js/keys.js`,
  `js/constants.js`, `js/edges.js` (the link routing), `js/rich.js` (paths and code in card texts), `js/order.js` (the order of card items),
  `js/marks.js` (the turning ring and the wave), `js/dates.js` (message and visit times);
  `js/components/Card.js`, `Choosers.js` (the link form's choosers), `HistoryPanel.js`, `MapCanvas.js`,
  `MapSplit.js` (the bar between the map and the card), `Header.js`, `Legend.js`), `src/konvolut/cards.py` (stamps), `src/konvolut/layout.py` (the
  shapes new topics must not overlap), `src/konvolut/state.py` and `src/konvolut/server.py` (the topic's
  colour). Tests: `tests/test_cards.py`, `tests/test_state.py`, `tests/test_server.py`, `tests/test_edges.py`,
  `tests/test_rich.py` and `tests/test_order.py` (they run `tests/js/edges_test.mjs`, `tests/js/rich_test.mjs`
  and `tests/js/order_test.mjs` with node). The page itself was checked with scripted headless Chromium
  on throwaway maps, outside the test suite (a standing project rule: no browser tests in the suite).
  User-facing description: the user guide, [The window](../guide/using-the-map.md#the-window) and
  [The card](../guide/using-the-map.md#the-card) (the page, the card's tabs, the scheme switch), and
  [The card file](../guide/files-and-configuration.md#the-card-file).

## Problem

The owner asked for a redesign of the page, with a generated mock-up as the main direction for the look.
What he asked for:

1. The marks at a dot (the open-debts badge, the reply dot or the "?" of a question, the unread-notes
   diamond) overlapped the circle. They had to move out, with a small gap between the circle and the mark.
2. The card had to become tabs: Debts (two columns, Inbox and Debts), Conclusions, Conversation (until
   then a panel laid over the map, opened by a button) and Settings ("What this topic sees" and "Who looks
   at this topic" as two columns; a colour choice could live there; more settings would come later).
3. The sample line of the "sees only conclusions" pill was invisible, so the pill looked crooked.
4. The look of the mock-up: links drawn as lines with corners instead of arcs (they read much better), the
   card and its items more interesting and with a little more room between items, and no description
   line under the card title.
5. A colour scheme switch (auto, light, dark); no "open since" at a debt, its date written with the time to
   the second; the quick-add fields at the top of their columns; a rule between a list and its folded
   "Done and dropped" group.

He also asked what else could be made nicer, with the mock-up as the main direction.

## Decisions and reasons

### Item stamps

**A new item is stamped with the local date and time to the second**, `YYYY-MM-DD HH:MM:SS`: a new
conclusion, debt and note, a debt's status change (done, dropped, deferred, reopened) and the debt made from
a note. Lines written before carry a date alone and keep it: they still parse (also the `DD.MM.YYYY`
notation) and are never rewritten unless the item is edited; a rewrite keeps a stamp's seconds and never
invents a time for an old date, so item keys and the fingerprints behind the "new" marks stay what they
were. Marking a note read keeps its stamp, because the stamp is part of the note's key, which the page's
buttons and focus use.

**What stays a calendar date:** a deferral's "until" (a time there is refused like any other bad date),
the dates of an import plan of `konvolut migrate`, whose items get the import's date when they have none,
and `konvolut read --since`. `cards.py` keeps two patterns apart for this: `DATE` (a calendar date) and
`STAMP` (a date with an optional time).

**Every item stamp on the card is shown as stored**: "2026-11-29 22:10:14", or "2026-03-02" for an old
item, for debts, notes and conclusions alike. At first notes and conclusions went through a short-date
helper ("28 Nov" for a date alone, the raw stamp for a new item), so one list mixed two forms; `def8d87`
removed it. A debt shows its stamp with the tooltip "Last status change" instead of "open since": a
deferral whose date has passed changes nothing in the file, so "open since" could be false. The
Conversation tab keeps its own short message times ("28 Nov 14:05").

### The tabs

**Four tabs under the card's head:** Debts (Inbox on the left, Debts on the right), Conclusions,
Conversation and Settings ("What this topic sees", "Who looks at this topic", then "Colour" and "About").
Two-column panels stack when the card itself is narrower than 720 px. This is a container query on the
card, not a window width: with the terminal in the window, the card is often 600 to 900 px wide inside a
wide window.

**The selected tab is page state**, kept when the current topic changes and remembered by the browser
(`konvolut.tab`); a stored value that is not a tab is ignored.

**All four panels stay mounted; the ones not selected are only hidden.** Text typed into a quick-add field
or chosen in the link form survives a tab switch, as it already survived a topic change. The stylesheet
spells out `[hidden] { display: none }` for the panels, so a `display` set on a panel never shows a hidden
one.

**Counts on the tabs:** Debts shows the open debts and, apart from them and never added in, the unread
notes of its Inbox (with a diamond); Conclusions shows their number; Conversation shows the
number of messages only when the map's state counts them for the topic on screen (the server counts its own
current topic, which can differ for a moment from the one just clicked). A screen reader gets the same
numbers in words.

**The Conversation tab** replaces the panel over the map and the flag that made the keyboard handler
swallow every key while it was open. It loads when the tab is entered, when the topic changes while it is
selected, and with its Refresh button, which keeps the messages on screen while the new ones load. It does
not refresh by itself.

**The card of the previous topic is inert while the new one loads.** A topic chosen on the page is current at
once and its card comes a moment later. Until then the previous card's lists stay visible but dimmed, `inert`
and `aria-busy`, so none of their buttons can act on the topic that was left; the forms already act on the new
topic. The title, the open-debts and unread counts and the colour row are taken from the map until the card
comes; the Conclusions count appears with the card.

**Focus after an action** (a debt marked done, a note marked read, a debt reopened) returns only within the
same topic and the same tab: to the same control if it is still there, else to the first control of the
same row, else, when the item moved into a folded group, to that group's summary. A tab restored at page
load never takes the keyboard, so in the embedded mode the terminal keeps it.

**Keys.** On the tab strip, Left and Right go to the tab before or after (round the ends), Home and End to
the first and the last; the tab is selected at once. The strip cancels these keys, and the page's keyboard
handler (`keys.js`) skips a key a control has already handled, so they no longer also switch topics. Inside
the Conversation tab the arrows scroll and read it and Esc puts the keyboard on the tab's button. While a
list of the link form's choosers is open, every key pressed on its trigger is the chooser's (see "The Settings
tab"). Everywhere else the arrows switch topics as before.

**The head** is the colour mark, the family and the title. The description moved to the title's tooltip (only
once the loaded card is the current topic's) and to Settings, "About". The line under the title that explained
the "new" marks ("'new': added or changed since your last visit here, ...") was later removed (`12329ae`):
when the card has new items, an asterisk in the colour of "new" follows the title instead. Its own tooltip,
and its label for a screen reader, says that "new" marks what was added or changed since the owner last left
this topic, and when that was (or that he has not visited it yet); the title keeps its own tooltip.

**Card items** (notes, debts, conclusions) were later rebuilt for reading speed (`12329ae`). Each is three
parts: a quiet head line (12 px, the secondary colour), the text (14 px, the main colour) and, for notes and
debts, the buttons, whose icons line up with the text. The head of a note is its sender's short name, a link
to that topic and the only strong word of the line, then its stamp; of a debt, its number and its stamp or the
words of its status ("done 2026-...", "deferred until ...", which left the button row); of a conclusion, its
stamp. "new" ends the head line. Items have 12 px above and below, the head 2 px over the text, the buttons 6
px under it. A quick-add field is the first row of its list, with the same hairline under it.

**Newest first.** The lists were later turned round, as the owner asked (`c428baa`): the inbox (unread and
read), the open, deferred and closed debts and the conclusions show their newest item first, under the
quick-add field. Notes and conclusions are ordered by their stamp, a date alone counting as that day's
00:00:00; items without a stamp come after the dated ones, and equal stamps and undated items go by their
place in the file, the later one first. Debts go by number, the highest first: numbers grow as debts are
written, while a debt's stamp is its last status change. Only the page sorts (`js/order.js`, a pure module
tested with node in `tests/js/order_test.mjs`, which returns sorted copies and keeps every item's key); the
card file keeps its order and the texts sessions receive are not changed. The Conversation tab stays oldest
first. The focus after an action is kept as before: it follows the same item into its new list, or to that
list's summary when the list is folded.

**Paths and code in item texts** are set apart: text in backticks (shown without them) and file paths are drawn
as code, in a monospace system font a little smaller than the text, on a quiet wash with rounded corners,
wrapping anywhere. `js/rich.js` cuts a text into plain and code pieces; it has no imports, so node tests it
(`tests/js/rich_test.mjs`). A path is a whole token (brackets and quotes before it and punctuation after it
stay outside) of letters of any alphabet, digits and `_ . @ % + ~ * { } [ ] < > -` joined by `/`, maybe with
`:line` or `:line-line`, that starts with `/`, `~/`, `./` or `../`, or ends in a known file extension, or
is all ASCII with a letter and ends with `/` or has two or more slashes. Dates and numbers with slashes
(`2026/11/30`, `80/20/0`), `HTTP/1.1`, `TCP/IP`, `24/7` and URLs are not paths.

The unread count on the Debts tab has a small gap between its diamond and the number. The card and the
choosers' lists have thin scrollbars in the page's colours.

### The Settings tab

**A link row is two lines, the same in both columns:** the linked topic's colour, its name (a link to it),
"new" and, in "What this topic sees", the button that removes the link at the right end; then its mode: the
three-way switch ("all", "conclusions", "sometimes", each with the sample line of its mode before the word)
or, in "Who looks at this topic", the mode's pill. Each line keeps a fixed least height, so rows of both
columns are equally high and nothing wraps by chance.

**The link form's choosers** (`js/components/Choosers.js`) replaced its two native selects. The topic is a
text field that filters the topics it can still link to as it is typed in, by short and full name, ignoring
case; its list shows each topic's colour, short name and full name (an ARIA combobox with a listbox). A short
name typed in full counts as chosen. The mode is a button showing the chosen mode's sample line and word (as
wide as the longest word, so it does not jump); its list shows each mode's sample line, name and what this
topic's session receives in it, as `context.py` builds it: everything (its conclusions and open debts, and
the way to read its conversation; new ones come with the owner's messages), only conclusions (new ones come
with the owner's messages), or one line (what it is about and where its card is, nothing later). Enter, Space
and Down open it. In a narrow column the field takes a row of its own, the mode button and Link the next
(the two wrap together, as one group).

**The lists are drawn in the browser's top layer** (the Popover API, `popover="manual"`), because the card is
a scrolling container with containment and would clip them. A list is placed from its trigger's rectangle,
below it or above it when there is more room there, at least as wide as the trigger (the topic list at least
320, so a long short name leaves room for the full name; the mode list at least 380), no higher than the room
on screen, with its own scroll. It closes when the card or anything else on the page scrolls (its own scroll
does not count), the window changes size, the card's tab or the current topic changes, on a press outside the
trigger and the list, and when the trigger loses the keyboard. The keyboard stays on the trigger: a press on a
list is cancelled and `aria-activedescendant` names the active option. While a list is open every key pressed
on its trigger is the chooser's: Up and Down move (the active option is scrolled into the list's view), Enter
chooses without submitting the form, Esc closes, and no key reaches `keys.js`, so the arrows never switch
topics and letters never fire shortcuts. With the topic list closed, Enter in the field submits the form as
before.

### The expand button and "Hide"

**"Hide map", at the end of the tab strip,** gives the card the map's height; "Show map" brings the map back
with the view it had, following a topic chosen meanwhile. The map stays mounted, only hidden, so nothing is
rebuilt; the choice is not remembered across reloads. While the map is hidden, the card takes the keyboard
where the map would (Ctrl+Alt+Space from the terminal).

**The header's "Hide map" became "Hide"** (key M, with the terminal in the window). It always hid the whole
Konvolut side (header, map and card) and gave the window to the terminal, so its old name was wrong, and
"Hide map" now names the card's button. The bar that brings the side back says "Show Konvolut".

**The header was later lowered** (`04853a2`), as the owner asked, from 48 to 40 px, so that a bar beside it
(the session tabs above the terminal) can be exactly as high and their edges line up across the window. The
height is one custom property, `--bar-h` on `:root` (the header's bottom border included); the buttons (Hide,
New topic, the scheme switch and, with the terminal in the window, the settings gear) are 28 px high with a
smaller key cap, the name and the session counter keep their sizes. The header no longer wraps to a second
line: at a Konvolut side of 600 px everything fits on one line, whatever the counter says; in a narrower side
the name gives way first, then the counter (each ends in an ellipsis), and what still does not fit is cut off.
The toast sits 8 px under the header (`calc(var(--bar-h) + 8px)`).

**The bar between the map and the card is dragged** (pointer capture) to share the height between them.
The stylesheet lays out the rows of `.main` with two custom properties as the shares (`--map-fr`,
`--card-fr`, 46 and 54 by default); the bar (`MapSplit.js`) only sets those, so "Hide map" (one row)
works as before and the share is back when the map shows again. The share is kept between limits that
leave the map 140 px and the card 96 px (its title and tab strip) when there is room for both, worked out
again whenever the height changes, and remembered by the browser (`konvolut.mapSplit`). The map follows
its new size; while the bar is dragged a view zoomed or moved by hand moves the least needed to keep the
current topic in sight. Both bars, this one and the one between the terminal and Konvolut, have a small
grip in their middle, drawn by the bar itself, so a press on the grip drags the bar and "Show Konvolut"
still takes the whole strip.

### The look and the scheme switch

**The mock-up was followed for its surface, not copied.** Taken: one system font
(`system-ui, -apple-system, "Segoe UI", "Helvetica Neue", Arial, sans-serif`), a flat surface with thin
dividers instead of boxed sections (a hairline between the columns), a lighter 48 px header (later 40 px) with a primary
blue "New topic", a 20 px card title, a tab strip with an accent underline, room above and below each item
(14 px at first, 12 px since the items got their head line), quiet item buttons with a small icon before each word, 34 px quick-add fields, and the same style
for the mode pill, the "new" mark, the empty states, the toast, the notice bar (now red, as the failures it
shows), the dialog, the legend and "Reset view". Not taken: its large branding, its textured background and
debt counts inside the circles, which would mix up with the number of background tasks drawn there.

**The accent is blue** (it was red). The current topic's ring, the links it looks at and the selected tab
follow it; red is kept for replies, questions and failures.

**The scheme switch is three icons in the header: Auto, Light, Dark.** Auto follows the system through the
stylesheet alone (`color-scheme: light dark`), also when the system changes while the page is open. Light
and Dark set `data-theme` on `<html>`, which fixes `color-scheme`. Every colour is defined once with
`light-dark(light value, dark value)`, which takes the value of the scheme in use, so there is one token list
and no second stylesheet. The choice is stored by the browser (`konvolut.theme`; nothing stored means Auto),
and a small classic script, `js/theme.js`, loaded before the stylesheet, sets it before the first paint, so
the page never shows the other scheme first. The terminal pane keeps its own colours in all three (ttyd's
dark ones unless another theme is chosen in the settings panel); the bar of session tabs above it takes the
terminal's background and text colour, whichever scheme the page has (`a0a5847`; see
[session-tabs-and-settings.md](session-tabs-and-settings.md)).

The tokens (`style.css`, `:root`):

| Token | Light | Dark | Used for |
|---|---|---|---|
| `--c-paper` | `#f7f6f2` | `#15181d` | the page under the card |
| `--c-panel` | `#fffefb` | `#1b2027` | the header, the map, fields, the dialog, the legend |
| `--c-ink` | `#1c2530` | `#e9edf3` | text |
| `--c-ink-2` | `#5b6470` | `#a8b2c0` | secondary text: stamps, counts, hints |
| `--c-rule` | `#dcddd8` | `#343d49` | dividers |
| `--c-field` | `#b4b8b2` | `#4e5868` | the edge of a field, a key cap |
| `--c-wash` | `#efefea` | `#252d38` | quiet controls: hover, a quiet filled button |
| `--c-accent` | `#304ffe` | `#8da2ff` | the current topic, what it looks at, the selected tab, focus |
| `--c-accent-wash` | `#e7ebff` | `#2a3354` | the current topic's halo, pressed buttons (scheme, link mode) |
| `--c-on-accent` | `#fff` | `#15181d` | text on the accent and on the red |
| `--c-looker` | `#526071` | `#aab6c5` | the links of topics that look at the current one |
| `--c-reply` | `#d9364d` | `#ff7387` | the agent answered or asks something; a failure |
| `--c-reply-wash` | `#fbe9ec` | `#3b2229` | the notice bar, a remove button under the pointer |
| `--c-wave` | `rgb(217 54 77 / 0.75)` | `#ff8a9b` | the wave round the reply dot and the "?" |
| `--c-new` | `#a4500f` | `#f0a35e` | new since the last visit; unread notes |
| `--c-new-wash` | `#fbecd9` | `#3a2a17` | the "new" mark |
| `--col-0` blue | `#3a74d4` | `#4f99f9` | topic colours (below) |
| `--col-1` orange | `#ce761b` | `#d38416` | |
| `--col-2` teal | `#2ea584` | `#33a987` | |
| `--col-3` lilac | `#cd8bd9` | `#ae59b4` | |
| `--col-4` grey | `#5b544c` | `#69625a` | |
| `--col-5` green | `#3c740d` | `#8cc86e` | |
| `--col-6` cyan | `#077a88` | `#18cbf6` | |
| `--col-7` pink | `#c044a4` | `#dea1cc` | |

### Mark geometry

**The marks lie outside the circle, 2 units (`MARK_GAP`) between the circle and the mark's painted edge**,
outline included, on the circle's diagonals, so the circle stays whole. Each mark has a fixed place,
whichever marks a topic has, so a mark never moves when another one comes or goes:

- the open-debts badge at the upper right (-45 degrees): radius 8.5 with a 1.5 outline, its centre 11.25
  beyond the circle;
- the reply dot (radius 5.85, outline 2, 8.85 beyond) or, in its place, the "?" of a question (radius 7,
  outline 2, 10 beyond) at the lower left; the reply dot lies inside the circle kept for the "?". Both send
  out a wave, two rings in the red that grow 7 beyond the mark's edge and fade: something here needs you (on
  the dark map in a lighter red at full strength, which a dull dark red was not);
- the number of background tasks in the middle of the dot, which no mark covers any more, as big as the
  badge's digits and growing with the circle;
- the arrow-key cap shown while Shift is held at the upper left, its painted lower right corner (outline and
  shadow included) on the diagonal, 2 from the circle;
- while the agent works or background tasks run, a ring in the topic's colour that turns (one turn in 1.3 s):
  an arc of 300 degrees, bright at its head and fading to its tail, 3 beyond the circle (2.4 wide) and painted
  under the marks; on the current topic 10.4 beyond it, between the selection ring and the edge of the halo.
  With reduced motion asked for, nothing turns or ripples: the working dot gets a dashed rim instead.

The unread-notes diamond that sat at the lower right was later taken off the map (`ea608fa`); the dot's
tooltip still counts the unread notes, and the Debts tab shows them.

On the current topic the marks lie on its selection ring (radius r + 6, 3.5 wide), whose line their outline
cuts. The label starts lower than before: its first baseline is 25 below the circle instead of 17, so its
tallest letters with their 2 px outline stay below the halo of the current topic (r + 13) and, on the
smallest circle (r 10.4), below the lower marks; the "starting..." or "queued" line follows it.

**The numbers are shared with `layout.py`.** `web/js/constants.js` (the page) and `layout.py` (which places a
new topic where its shapes overlap nothing) hold the same values: the radius rule, `MARK_GAP`, the badge and
"?" sizes and distances, `LABEL_Y`, `LINE_H` and the key cap's size. A change on one side is a
change on the other; both files say so at the top. `layout.py` keeps a mark's place free even when the topic
has no such mark, so an arriving reply never lands on a neighbour. A test (`tests/test_state.py`) checks that
the shapes of one topic do not overlap each other on the smallest and a large circle, with labels of one and
two lines.

**The dots sit on a grid.** A dragged dot's centre snaps to an invisible grid of 20 canvas units (`GRID` in
`constants.js` and in `layout.py`), and `layout.py` places new topics on the same grid (`f20a1fb`).

### Link routing

Only the current topic's links are drawn, as before. Their three line styles (solid and thick, dashed, dotted,
for the three link modes) and two colours (the accent for what the current topic looks at, grey for who looks
at it) stayed. The routing was later rewritten (`7b1749b`, then `c7e776b`, `6d0d54e`, `4b2920b` and `13c8b9d`;
the owner's crowded map had up to ten lines squeezed at one side, slopes other than 45 degrees and lines
crossing each other); this section describes the rewrite. The geometry lives in `web/js/edges.js`, a module
without imports that node tests (`tests/js/edges_test.mjs`, run by `tests/test_edges.py`, skipped without
node); `MapCanvas.js` only draws what it returns.

**One line per neighbour.** Every drawn link has the current topic (the hub) at one end, so the hub and each
other topic T get one line. A single link has one arrowhead. A pair (each looks at the other) is one
continuous line with an arrowhead at each end; it changes colour and stroke at its middle: the half that ends
at T is "the hub looks at T" (accent, that link's stroke), the half that ends at the hub is "T looks at the
hub" (grey, that link's stroke). The split lies in the middle of the segment that holds the line's midpoint,
so no corner lies at it, and at least 12 from either end. Where that place lies in another topic's label or
closer than 12 to another dot's circle, a change of colour there would read as a link of that topic, so the
split moves along the line to the nearest place that is clear of them and 6 or more from a corner; a pair line
with no such place costs the search as much as a corner in a label (below). A pair whose line is shorter than
24 (two arrowheads and a little) is drawn as "the hub looks at T" alone. The tooltip of a pair names both
directions; the legend shows a sample.

**Sides and ports.** A line leaves the side of the hub its dominant axis points to (left or right when T is
further away across than up or down, else top or bottom) and meets T in the middle of T's side. The lines of
one side of the hub lie 10 apart, centred, in the order of their neighbours' bearings as seen from the hub
(ties by id), so they do not cross where they leave it; with many lines the spacing shrinks so that all of
them stay within the selection ring (r + 6). A line that can only be straight (below) needs no port, but one
that leaves the halo near the side's axis keeps a place in that order, so the routed lines beside it do not lie
on it. A neighbour exactly on the side's axis (the two dots in one row or column of the grid) gets the port on
the axis and the others move aside in the same order, so its line runs straight from centre to centre: with the
ports centred it left a few units off the axis and stepped across near T, and two aligned dots looked as if they
were not (the owner's report of 30.11). When the shift crowds the other ports, a line that the search drew
straight from the hub's centre, well off the axis, gives its port back and the lines are placed once more.

**Shape.** Every part of a line runs across, up or down, or at 45 degrees. In the side's frame a *bend* runs
from its port to R + q, crosses the whole sideways difference in one 45-degree diagonal and runs on to T. R is
the hub's arrow stop on that side, q anything from 0 to the room left (`q_max`); `q_max / 2` gives equal runs,
the earlier look. A run that ends in an arrowhead keeps 10 (the arrowhead's length) beyond its stop, so the
arrowhead lies on the run and points at its dot. A T near the hub's diagonal leaves a bend no room; it gets an
*elbow*: a run, a diagonal and a run at right angles to the first, which meets T on the side that faces the
hub's axis. An elbow may also leave the hub by the side its smaller axis points to, from a port 10 beyond that
side's own ports towards T (at most r + 6 from the axis). A dot in the way of every bend (straight between the
hub and T, say) gets a *detour*: a bend that steps aside 20 to 80 beyond both ends' places across, runs past
the dot and steps back (two more corners). A *straight line* runs from the hub's centre to T's. Within 5
degrees of a run or a diagonal it is the calmest shape of all: one line where the others need two or four
corners. Further off it is the fallback where every other shape would run over a dot, along another line or
through a label: an odd slope is ugly but true. Corners are rounded with a radius of 6, at most a third of
either part. There is no steeper middle part any more.

**Choosing the shapes.** A small deterministic search: each line gets candidates (its bends every 8 of q, its
elbows every 8 of their diagonal, a few detours, the straight line) and each candidate a cost. A label right
under a dot names that dot just as the dot does, so the costs are ordered by how badly a line would mislead:

- 2000 for every crossing with another line outside the hub's halo, and for lying on another line (closer
  than 1.5 for more than 10), since the two then read as one; 2000 for every other dot whose circle (r + 5) it
  passes, since it then reads as a link to that dot;
- 600 for every other topic it would read as a link of without touching its dot: a corner inside that
  topic's label box (the same box as `layout.py`, without the empty tag line) or closer than 12 to its circle,
  more than 20 of the line inside the label (it strikes the text through), or a pair's colour change that
  finds no clear place (above);
- 250 for every other label box it crosses at all, more than any two shapes differ;
- 100 when it runs along another line, within 6 degrees of parallel, closer than 8 for more than 10, so that
  at a glance one seems to go where the other goes; not counted for two lines routed from the ports of one
  side on their first runs, which lie at their ports' spacing by design (a straight line has no port: it
  counts);
- last, what its shape costs: 1 for every corner, 0.5 for every unit away from the preferred q or diagonal, 30
  for an elbow, 120 for a detour, and for a straight line by how far its slope lies from the nearest multiple
  of 45 degrees: a tenth per degree up to 5 degrees (less than one corner, so it beats a bend with short runs,
  an elbow or a detour, and only an exact run or diagonal costs nothing), then rising steeply, with the square
  root of the excess, so that 6 degrees already costs more than a clean elbow, up to 150 more at 22.5
  degrees.

The search starts twice: from the lines placed one by one, the ones with the fewest candidates first, each
taking its cheapest candidate against those placed before it; and from every line straight (straight lines
never cross each other). Each time every line is then placed again against all the others, twice, and the
cheaper result is kept. A line that still costs more than 60 is then moved together with each other line that
is in the way of one of its cheaper candidates, all pairs of their candidates, since one line alone cannot
leave a place where each blocks the other's better way (the lines in the way of none are left out: on a
crowded hub they took most of the time and seldom changed a line). The same map gives the same lines. The
result is remembered while the current topic, its links and the dots' places, sizes and labels stay the same,
so the render each poll causes, twice a second, does not route again. On the owner's two maps the routing takes at
most about 4 ms per current topic; fourteen neighbours on a ring (19 links) take about 8 ms, twenty two-way
neighbours 24 to 56 ms.

On the owner's two maps (25 topics with links, 76 lines) an offline measurement of every topic as the current
one, against the previous costs: no crossings and no line over another dot, before and after; no corner in
another topic's label and no colour change in it (2 and 1 before); no corner within 12 of another dot's circle
(8 before); no two lines along each other closer than 8 (4 before, one of them two diagonals 5.4 apart past an
arrowhead); 13 lines cross another label (14 before) and 8 strike its text through (9 before). 33 lines are
straight (13 before): every line whose own slope is within 5 degrees of a run or a diagonal and whose straight
line touches nothing is now drawn straight (12 were not), and 13 straight lines are more than 5 degrees off
(7 before; 4 of them lie at 5.0 degrees, 9 are the fallback where every 45-degree way would mislead). The lines
that still strike a label's text all lie in one crowded corner of one map, where a label touches the circle of
the dot below it, so every line into that dot from above runs through the label.

**Ends.** A line out of the hub starts at the edge of its halo (r + 13), which hides what lies under it; a
line out of T starts 3 beyond T's circle. An arrowhead at T has its tip 6 beyond T's circle; one at the hub
stops outside the halo (r + 16) or, coming from below, 8 under the label's last baseline; a dot up against the
label leaves no room there, and the tip falls back to the circle outside the halo (r + 16). The cuts walk the
line, so a tip lies exactly on its circle (or level). The arrowhead is 10 long and 8 wide; the line ends 6
before the tip, inside the arrowhead, so its width never blunts the point. A straight piece shorter than the
arrowhead starts 10 before the tip, its base under the other dot or the halo; with the other dot almost
touching the hub's halo nothing is left and the link is not drawn (it is still listed in Settings).

**What is and is not guaranteed.** Every part of a routed line is horizontal, vertical or at 45 degrees, every
arrowhead points at its dot, and the node test's scenes come out without crossings: four neighbours of which
two must go straight; two neighbours at the same height; fourteen neighbours on a ring; a short pair; three
neighbours whose preferred shapes cross; and the following ones, which also come out without the defect they
stand for: a dot in the way of a line along the hub's axis (the line steps round it, a detour); neighbours 7
to 8 degrees off the hub's diagonal (elbows, not straight lines); a pair whose elbow would turn under a third
dot, in its label; neighbours on and 4 degrees off the hub's diagonal, drawn straight; two neighbours whose
diagonals could lie 5 apart; a neighbour in the hub's row or column of the grid, drawn straight on the axis,
also on a crowded side; an elbow beside a port that another line gave back, which lies 10 beyond the port
still there. Nothing more: a map can be arranged so that a crossing, a line over a dot or a line through a
label remains, for example a dot right behind another on the same straight line from the hub, or a label that
touches the circle of the dot below it. Two straight lines into the hub a few degrees more than 6 apart are
not counted as running along each other, so their arrowheads may end close together at the hub. Lines keep 5
off a dot's circle, which does not cover its marks: a line may pass close to an open-debts badge. On random
scenes of 4 to 11 neighbours, drawing straight lines from the hub's centre instead of from their ports (as the
plan first had it) cut the crossings from 106 to 29 in about 1100 maps. On the owner's crowded map the current
topic with 12 links went from 1 crossing and 64 units of lines of different topics within 4 of each other to
none of either.

### A colour of its own for a topic

**The palette has eight named colours:** blue, orange, teal, lilac and grey, which the families take by their
order in `state.json` (repeating after five), and green, cyan and pink, the hues the families lack. Each has
its own value in the light and in the dark scheme (see the token table). In normal vision every one of the
three added colours is 13 or more (OKLab distance times 100) from every other colour of its scheme, 12 or more
from the red and the accent, and 4.5:1 or more against the map.

**Storage and API.** `state.json` keeps the choice as an optional `"color"` on the topic, the palette index;
without it the topic has its family's colour, as before, and a value written by hand that is not such an
index counts as none. `POST /api/topic/color {id, color}` sets it; `color: null` removes it; anything but a
whole number from 0 to 7 (a boolean included) is refused. The state answer carries it on the map's topics,
and the card answer on both link lists.

**On the page** one function gives every topic's colour (its own, else its family's), and everything coloured
by topic uses it: the dot, the turning ring of its working agent, the card head and the swatches of the link
lists.
The Settings tab has a "Colour" row: "As the family" and the eight swatches, one group of radio buttons (Tab
comes in at the chosen one, the arrows choose, the chosen one is ringed). The drawn topic takes a choice at
once; the next map state brings it everywhere else. If the save fails, the topic gets back the colour the
server last confirmed, and only the answer of a topic's latest choice counts (`2fea5af`).

**A new topic takes the family of the topic it is made next to, not that topic's own colour**, and the
new-topic form says so.

### Ordering of answers

The plan review reproduced two response orders that showed wrong results, and both were fixed with the
tabs (`6421c35`):

- a failed older conversation (or card) request no longer puts its error on a newer result;
- a card read sent before a change no longer overwrites the card that the change's answer brought: the
  change's answer makes the read still on its way void.

The second fix assumed that such a read was always older than the change. The implementation review found
the order where it is not: a debt marked done with a slow answer, a link removed meanwhile, a poll's card
read without that link, then the debt's answer, which voided that read and showed its own card with the
link still on it. No poll repaired it, as nothing a poll compares had changed, and the link's buttons kept
working. Now an answer that voids a read still on its way reads the card once more (`870e1d1`).

## Where the review was overruled

The plan was reviewed by a second model before the work began, and the five commits were reviewed again
afterwards. Most of its points were taken (see below). These were not:

- **Marks far out beyond the halo.** The review proposed reserving a ring of r + 16 around every dot and
  placing the marks beyond it, about 25 units from the circle (the reply mark straight above). The marks were
  kept at the circle's diagonals with a 2-unit gap instead, on the selection ring of the current topic. The
  owner asked for a small gap; marks 25 units out no longer read as belonging to their dot, and every topic
  would take much more room, so the placement of new topics would fill the canvas sooner. The ring is a thin
  line that the marks may cut.
- **Left and right attachment only.** The review proposed attaching links at the left and right sides only,
  with a detour of three or five runs round the dots for neighbours above or below each other. Links attach
  at all four sides instead: a dot straight above or below another gets a short vertical link, not a long
  detour. The cost: a line from below passes behind the label (its outline keeps it legible), and a line into
  the current topic from below stops under its label.
- **A select for the colour scheme.** The review preferred a compact native select. The switch is three
  icons: one click, the state visible at a glance, and about 100 px of header.
- **Deferring the topic's own colour.** The review advised leaving it for later. It was kept, because the
  owner had asked for a colour choice in Settings; the review's conditions for it were all met (the server
  passes the colour on every topic list, index 0 counts, booleans are refused, every swatch uses the one
  colour function, the new-topic form no longer promises "the same colour").
- **The slanted middle part.** The implementation review asked, when the facing sides leave no room for a
  45-degree middle part, to choose other sides instead of a steeper slope. The slant was kept: the rule
  "leave at the facing side" stays predictable, a dragged dot's links do not jump between sides, and the
  slant appears only where one dot lies nearly on a diagonal from the other; it is then a little steeper
  than 45 degrees, more so the closer the dots are. (The later rewrite of the routing has no slanted part:
  such a link is a straight line between the two centres.)

## What review changed

From the plan review, taken as amendments:

- the previous topic's card is inert while the new one loads, instead of its buttons acting on the topic
  that was left;
- the conversation flag was replaced by the selected tab, with explicit key rules; the page's keyboard
  handler skips keys a control has handled;
- the two response-ordering defects it reproduced were fixed (an older failure on a newer result; a card
  read sent before a change);
- focus restoration is limited to the same topic and tab, and goes to the folded group's summary; hidden
  panels are hidden explicitly; a restored tab does not take the keyboard from the terminal;
- a Refresh button for the conversation instead of automatic refresh;
- separate patterns for item stamps and calendar dates; marking a note read keeps its stamp; the tooltip
  "Last status change" instead of "open since";
- the existing meaning of "new" (changed since the last visit to the topic) was kept, without per-tab
  tracking;
- the mark places are kept free in `layout.py` even when a mark is absent; the label moved down;
- the separate counts on the Debts tab; columns that stack by the card's width, not the window's; the mode
  pill's sample line restored by fixing its selector, not by removing padding.

From the implementation review: four of its five findings were fixed (`870e1d1`, `5446660` for two of them,
`2fea5af`); the fifth, the slanted middle part, was kept (above). For the colour it suggested allowing one save
at a time; the fix lets the latest choice's answer decide and restores the colour the server confirmed, which
keeps the swatches responsive.

## Known limits

- **Paths are found by a rule, not by knowing the files:** a list of ASCII words with two slashes
  (`auto/light/dark`) is drawn as a path, a product name with a file extension (`Node.js`) as a file, and a
  path with a space inside (`<topic name>`) is cut at the space.
- **Up on the closed mode button switches topics,** as on any other button of the card: only Enter, Space and
  Down open its list.

- **Obstacles are avoided only as far as a small search finds:** a link may still cross another link or
  another dot, or pass behind a label (see "What is and is not guaranteed" under Link routing).
- **Close dots:** near the limit where a link is left out, its line is only the arrowhead, and an arrow out of
  the current topic shows only its point beyond the halo. A dot right under the current topic's label gets an
  arrow that ends behind the label's letters.
- **Crowded sides:** with many routed links at one side of a small current topic (eight lines on a radius of
  10.4), the lines are about 5 apart and their arrowheads, 8 wide, overlap into one jagged edge; every line
  still ends at the dot. At the upper right of a small current topic, the tip of the outermost arrow can end partly
  under the open-debts badge, which reaches beyond the halo there.
- **Two windows of one map share the scheme only after a reload:** the choice is stored by the browser and
  read when the page loads.
- **The palette's closest pairs are closer than chart palettes usually aim for:** 13.0 apart in the light
  scheme (grey and cyan) and 13.3 in the dark one (teal and green), in normal vision; for protan or deutan
  vision cyan and pink come to 6.6 (light) and 7.4 (dark). The names beside the dots tell such topics apart.
  The five family colours kept their earlier values, and some are below 3:1 against the map (lilac in the
  light scheme, grey in the dark one).
- **The conversation does not refresh by itself**; its Refresh button loads it again.

## Ideas left for later

- keep the scroll position of each tab;
- hide the zero-debt badges of topics unrelated to the current one;
- emphasise one relationship on hover or keyboard focus, dimming the other links;
- automatic refresh of the conversation, without losing the place being read;
- keys 1 to 4 for the tabs;
- a cap on the line length of card text in wide windows;
- smaller arrowheads at a crowded side of a dot.
