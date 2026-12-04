# The map page on Preact and htm

- **Status:** implemented.
- **Date:** 2026-11-29.
- **Commits on main:** `f5151e0` (Rewrite the map page on Preact and htm). Features that were in
  progress on other branches were ported onto the components afterwards: `126d04d` (the waiting,
  background and wave marks), `23e225a` (the embedded terminal, as `TerminalPane`), `97ce51c` (review
  fixes for the terminal pane); `11c51c1` and `9506f71` later changed what a poll may change during a
  drag.
- **Code:** `src/konvolut/web/` (`js/lib.js`, `js/store.js`, `js/api.js`, `js/components/`,
  `vendor/`). Test: the asset test in `tests/test_server.py`.
- **Later:** the conversation panel over the map described here became the Conversation tab of the card,
  and the ordering rules for card answers were extended (the answer of a change against card reads still
  on their way); see [card-tabs-and-look.md](card-tabs-and-look.md).

## Problem

The page was about 1 200 lines of hand-written DOM code in 13 modules, with no libraries and no
build step. Every poll or card answer redrew whole parts of the page by hand, and focus was restored
through a lookup trick. This had already produced bugs of the kind "a redraw wipes what the owner was
doing", found by an earlier review and still open:

- the "defer until" date picker of a debt was reset when the card was redrawn;
- a successful "add debt" answer wiped the text the owner had already typed for the next debt.

## Decisions and reasons

**1. Rewrite the whole page with Preact and htm.** Preact gives function components and hooks with
an API compatible with React; htm writes the markup as tagged template strings, so there is no JSX
and no build step. What the owner is typing or choosing lives in component state, so a redraw from a
poll no longer resets it: both bugs go away by construction rather than by two local patches. The
code is written so that a later move to React stays cheap.

**2. No build, no Node.js, nothing from the network.** Preact 11.2.0 (core and hooks) and htm 3.1.1
are vendored in `web/vendor/` with their licences and the npm integrity hashes of the tarballs
(`vendor/README.md`). The only edits: source-map comments removed, and the hooks file imports
`./preact.js` instead of the bare package name, so the browser resolves it without an import map.

**3. One import module.** Only `web/js/lib.js` imports the vendored files. It also lists the renames a
move to React needs, which are the places where Preact core (without its compatibility layer) and
React differ: `onInput` for live text (React's `onChange`), `onDblClick` (React's `onDoubleClick`),
SVG attributes by their real names, `render` versus `createRoot`, and the wheel handler that React
registers as passive.

**4. React-compatible style.** Function components and hooks only: no class components, no signals,
nothing specific to Preact.

**5. One store, components drawn from it.** `store.js` holds the last map state from the server, the
drawn topics, the map version, the current topic, the loaded card and the conversation's data
(today the card's Conversation tab), plus a few interface flags. Text being typed, the chosen defer
date, the new-topic form and which conversation messages are expanded stay inside their components.
Topic points are keyed by topic id and card items by stable keys, so DOM nodes, running animations,
focus and caret survive redraws.

**6. Server and its API unchanged.** No Python change apart from the test. DOM ids and CSS classes
were kept, so `style.css` changed only where the structure had to. The saved manual view keeps its
browser storage key and format (`konvolut.view`), so a view saved by the old page is restored.

**7. The ordering rules of the old page are kept** (they are listed at the top of `js/api.js`):

- moves and focus changes go to the server one at a time, in order; while any is pending, poll answers
  are not applied, unless the poll was forced after creating a topic;
- focus is optimistic: a clicked point is current at once, and the server's answer may correct it;
- the drawn topics are rebuilt only when the map version changes; otherwise only their live numbers
  change;
- a card or conversation answer is applied only for the current topic and only if no newer request
  was sent; the card is reloaded when the current topic changes, the map is rebuilt, the topic's card
  file changed, after every move or focus answer and after link changes;
- a request from the terminal (Ctrl+Alt+N, Ctrl+Alt+Space) is handled once per number: the first
  number seen is only recorded, and a request older than 15 seconds is ignored.

## How the build differs from the plan

- **Drag.** The plan kept the old rule "no poll answer is applied while a point is dragged". After a
  press whose button release never reached the page had frozen every mark for minutes, `11c51c1` and
  `9506f71` changed it: during a drag the live numbers are applied; the drawn topics are rebuilt only
  after the drag; before the point has moved, the current topic follows the server.
- **The terminal frames are made by hand.** The plan's goal was no hand-made DOM outside the
  libraries. The embedded terminal, ported after the rewrite, is the one deliberate exception: Preact
  draws only the fixed parts of the pane and an empty box, and the terminal frames inside that box are
  created, shown and removed by the pane's own code, which Preact never looks into. That way no poll
  or render ever moves or reloads a terminal.
- **The defer picker closes when another topic's card is shown**, instead of moving to that topic's
  debt with the same number.
- **Tests.** The existing asset test was extended (it follows the new imports and checks that only
  `lib.js` imports the libraries) instead of adding a new test file.

## Rejected options

- **Patching the two bugs in the hand-written code.** The plan review pointed out that this is the
  simpler fix if the bugs are the only goal. It was not taken, because the decision was to move the
  page to a component model where local state survives redraws in general, and to keep a later move
  to React cheap.
- **A build step or JSX.** Konvolut needs nothing installed beyond Python's standard library and a
  few programs; a build step would add Node.js and a toolchain.
- **Loading the libraries from a CDN.** The page loads nothing from the network.
- **Signals, class components with `this.state`, Preact's compatibility layer.** Signals are specific
  to Preact; function components with hooks are the style both libraries share, so the page uses only
  that, and the few naming differences are listed instead of hidden behind a compatibility layer.
- **Keying the whole card by topic.** The plan proposed it so that switching topics resets the card's
  fields; review showed that the quick-add fields of the old page keep their text across topic
  changes, and that this would delete drafts (see below).

## What review changed

The plan was reviewed before implementation; all eleven findings were accepted as amendments:

- extend the existing asset test (follow `../` imports and minified imports, skip vendor
  documentation and licences) instead of a test that could not pass next to it;
- a successful quick-add answer clears its field only if the field was not edited since the request
  was sent (for debts and conclusions);
- the quick-add forms stay outside any part of the page keyed by topic, so their drafts survive a topic
  change; only controls that need it are reset;
- card and conversation answers keep both checks: current topic and latest request;
- the card is also reloaded on every map rebuild (links may have changed while the card file did not),
  after link changes and after move and focus answers;
- Preact core event and attribute names are used (`onInput`, `onDblClick`, real SVG attribute names)
  and listed in `lib.js` as the rename list for React;
- during a drag, coordinates and movement detection stay synchronous in the pointer handlers; only
  drawing may wait for an animation frame, and release or cancel flushes or cancels a pending frame;
- requests from the terminal keep the old rules exactly (first number only recorded, only the
  new-topic action, only when younger than 15 seconds); the focus-map request (Ctrl+Alt+Space) came
  later with the embedded terminal and follows the same rules, and it is also ignored while the
  new-topic dialog is open;
- the conversation panel is fetched when opened and when the topic changes, not when its message
  count changes;
- focus is restored by a stable control key when a row moves between lists (a note moving from
  unread to read);
- both bug reproductions first had to fail on the old page and then pass on the rewrite.

## Open items

- **Two known ordering defects were left as they were.** A poll answer sent before a move and
  received after the move has finished can bring the page back to the previous topic (only pending
  moves block poll answers). After midnight the debt counter and the card can disagree until the
  card is loaded again.
- **No browser tests in the permanent suite** (a standing project rule). Page behaviour is checked
  in a headless browser outside the test suite.
- **A move to React** is prepared but not planned: one import module plus the rename list in
  `lib.js`.
