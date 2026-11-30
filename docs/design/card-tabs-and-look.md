# The card in tabs, the new look and the map's marks and links

- **Status:** implemented.
- **Date:** 2026-11-30.
- **Commits** (made on the branch `canvas-design`): `1b8d6fb` (card items stamped with the local time to
  the second), `102e4a2` (the card in tabs: Debts, Conclusions, Conversation, Settings), `4d2b07b` (a calmer
  look and an Auto, Light or Dark colour switch), `7522623` (marks outside the dots, links in straight runs
  with rounded corners), `275d2ac` (a colour of its own for a topic). Fixes after the implementation review:
  `4ce0ffe` (a change's answer no longer keeps a removed link on the card), `a223c4e` (links at a crowded
  side stay within their dot), `cfe777f` (a failed colour choice gives back the confirmed colour),
  `b5c93c5` (every item stamp shown as stored), `7753d2d` (the migration texts name the Conversation tab).
- **Code:** `src/konvolut/web/` (`style.css`; `js/theme.js`, `js/store.js`, `js/api.js`, `js/keys.js`,
  `js/constants.js`; `js/components/Card.js`, `HistoryPanel.js`, `MapCanvas.js`, `Header.js`, `Legend.js`),
  `src/konvolut/cards.py` (stamps), `src/konvolut/layout.py` (the shapes new topics must not overlap),
  `src/konvolut/state.py` and `src/konvolut/server.py` (the topic's colour). Tests: `tests/test_cards.py`,
  `tests/test_state.py`, `tests/test_server.py`. The page itself was checked with scripted headless Chromium
  on throwaway maps, outside the test suite (a standing project rule: no browser tests in the suite).
  User-facing description: the README's introduction (the page, its tabs, the scheme switch) and "Card
  file".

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
helper ("28 Nov" for a date alone, the raw stamp for a new item), so one list mixed two forms; `b5c93c5`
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

**The card of the previous topic is inert while the new one loads.** A topic chosen on the page is current
at once and its card comes a moment later. Until then the previous card's lists stay visible but dimmed,
`inert` and `aria-busy`, so none of their buttons can act on the topic that was left; the forms already
act on the new topic. The title, the tab counts and the colour row are taken from the map until the card
comes.

**Focus after an action** (a debt marked done, a note marked read, a debt reopened) returns only within the
same topic and the same tab: to the same control if it is still there, else to the first control of the
same row, else, when the item moved into a folded group, to that group's summary. A tab restored at page
load never takes the keyboard, so in the embedded mode the terminal keeps it.

**Keys.** On the tab strip, Left and Right go to the tab before or after (round the ends), Home and End to
the first and the last; the tab is selected at once. The strip cancels these keys, and the page's keyboard
handler (`keys.js`) skips a key a control has already handled, so they no longer also switch topics. Inside
the Conversation tab the arrows scroll and read it and Esc puts the keyboard on the tab's button.
Everywhere else the arrows switch topics as before.

**The head** is the colour mark, the family and the title. The description moved to the title's tooltip
(only once the loaded card is the current topic's) and to Settings, "About".

### The expand button and "Hide"

**"Hide map", at the end of the tab strip,** gives the card the map's height; "Show map" brings the map back
with the view it had, following a topic chosen meanwhile. The map stays mounted, only hidden, so nothing is
rebuilt; the choice is not remembered across reloads. While the map is hidden, the card takes the keyboard
where the map would (Ctrl+Alt+Space from the terminal).

**The header's "Hide map" became "Hide"** (key M, with the terminal in the window). It always hid the whole
Konvolut side (header, map and card) and gave the window to the terminal, so its old name was wrong, and
"Hide map" now names the card's button. The bar that brings the side back says "Show Konvolut".

### The look and the scheme switch

**The mock-up was followed for its surface, not copied.** Taken: one system font
(`system-ui, -apple-system, "Segoe UI", "Helvetica Neue", Arial, sans-serif`), a flat surface with thin
dividers instead of boxed sections (a hairline between the columns), a lighter 48 px header with a primary
blue "New topic", a 20 px card title, a tab strip with an accent underline, 14 px of room above and below
each item, quiet item buttons with a small icon before each word, 34 px quick-add fields, and the same style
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
the page never shows the other scheme first. The terminal pane stays dark in all three.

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
  out a wave, two rings in the red that grow 7 beyond the mark's edge and fade: something here needs you;
- the number of background tasks in the middle of the dot, which no mark covers any more, as big as the
  badge's digits and growing with the circle;
- the arrow-key cap shown while Shift is held at the upper left, its painted lower right corner (outline and
  shadow included) on the diagonal, 2 from the circle;
- while the agent works or background tasks run, a ring in the topic's colour that turns (one turn in 1.3 s):
  an arc of 300 degrees, bright at its head and fading to its tail, 3 beyond the circle (2.4 wide) and painted
  under the marks; on the current topic 10.4 beyond it, between the selection ring and the edge of the halo.
  With reduced motion asked for, nothing turns or ripples: the working dot gets a dashed rim instead.

The unread-notes diamond that sat at the lower right was later taken off the map; the dot's tooltip still
counts the unread notes, and the Debts tab shows them.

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

### Link routing

Only the current topic's links are drawn, as before. Their three line styles (solid and thick, dashed,
dotted, for the three link modes) and two colours (the accent for what the current topic looks at, grey for
who looks at it) stayed.

**Sides.** A link leaves its source at the side that faces the target and enters the target at the side that
faces the source: left or right when the two dots are further apart across than up or down, else top or
bottom.

**Shape.** The line runs straight out, crosses the whole sideways difference in one 45-degree diagonal and
runs straight in. The two runs are equal, so the diagonal sits in the middle. Corners are rounded with a
radius of 6, at most a third of either part, so a short part never gets a loop.

**Fallbacks**, in order:

- without room for two runs of 16 and a 45-degree diagonal, the runs keep 16 and the middle part takes the
  slope it needs (steeper than 45 degrees);
- without room even for two runs of 16 (the dots close together), one straight line joins the two dots;
- a straight line shorter than its arrowhead starts 10 before the arrow's tip, so the arrowhead is whole; its
  base lies under the other dot or under the current topic's halo, which are painted over the links;
- without room for the tip under the current topic's label (a dot below it, up against the label), the arrow
  stops outside the halo, as from the other sides, and passes behind the label;
- only with the other dot almost touching the current topic's halo (6 or less between them, 19 or less between
  the circles) is the link not drawn; it is still listed in Settings.

**Ends.** A line starts 3 beyond an ordinary source and at the edge of the current topic's halo (r + 13),
which hides whatever lies under it. Its arrow's tip stops 6 beyond an ordinary target and outside the halo
of the current topic (r + 16), or, when it comes from below and there is room, under the current topic's
label, whose bold letters had hidden the arrowhead. The arrowhead is 10 long and 8
wide; the line ends 6 before the tip, inside the arrowhead, so its width never blunts the point. A line that
meets a dot beside the centre line starts and stops where that offset line really meets those circles (or,
under the label, that level), in the runs and in the straight fallback alike (`a223c4e`; before, the tip of a
straight fallback could land inside a large circle).

**The pair rule.** When two topics link to each other, both lines take one way, each 4 to its own right: they
run side by side, 8 apart, and share their corners, which are measured from the stops at both dots whichever
way a line goes. So the two lines do not swap places when the other topic becomes current.

**The spread at a side and its bound.** Links that meet the same side of a dot do not meet in one point: they
lie 10 apart along that side (a pair counts as one, 8 wide), in the order of the dots at their other ends, so
they do not cross at the dot. The spread stays within the dot (`a223c4e`): its outermost lines lie at most the
circle's radius from the centre line, or the selection ring's (r + 6) at the current topic. With more links
than fit, the spacing and the pairs' width shrink together; a pair keeps the narrower width of its two ends,
so its lines stay parallel all the way. Before this bound, a small current topic with eight links at one side
had its outer lines start and end more than 20 units beside the dot, their arrowheads pointing at empty
space.

**No obstacle avoidance.** A link may cross another dot or pass behind a label on its way.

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
server last confirmed, and only the answer of a topic's latest choice counts (`cfe777f`).

**A new topic takes the family of the topic it is made next to, not that topic's own colour**, and the
new-topic form says so.

### Ordering of answers

The plan review reproduced two response orders that showed wrong results, and both were fixed with the
tabs (`102e4a2`):

- a failed older conversation (or card) request no longer puts its error on a newer result;
- a card read sent before a change no longer overwrites the card that the change's answer brought: the
  change's answer makes the read still on its way void.

The second fix assumed that such a read was always older than the change. The implementation review found
the order where it is not: a debt marked done with a slow answer, a link removed meanwhile, a poll's card
read without that link, then the debt's answer, which voided that read and showed its own card with the
link still on it. No poll repaired it, as nothing a poll compares had changed, and the link's buttons kept
working. Now an answer that voids a read still on its way reads the card once more (`4ce0ffe`).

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
  than 45 degrees, more so the closer the dots are.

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

From the implementation review: four of its five findings were fixed (`4ce0ffe`, `a223c4e` for two of them,
`cfe777f`); the fifth, the slanted middle part, was kept (above). For the colour it suggested allowing one save
at a time; the fix lets the latest choice's answer decide and restores the colour the server confirmed, which
keeps the swatches responsive.

## Known limits

- **No obstacle avoidance:** a link may cross another dot or pass behind a label.
- **Close dots:** near the limit where a link is left out, its line is only the arrowhead, and an arrow out of
  the current topic shows only its point beyond the halo. A dot right under the current topic's label gets an
  arrow that ends behind the label's letters.
- **Crowded sides:** with many links at one side of a small current topic (eight lines on a radius of 10.4),
  the lines are about 4 apart and their arrowheads, 8 wide, overlap into one jagged edge; every line still
  ends at the dot. At the upper right of a small current topic, the tip of the outermost arrow can end partly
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
- a resizable split between the map and the card;
- automatic refresh of the conversation, without losing the place being read;
- keys 1 to 4 for the tabs;
- a cap on the line length of card text in wide windows;
- smaller arrowheads at a crowded side of a dot.
