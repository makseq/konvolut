# Card actions: check, build, archive, and the fate of a note

- **Status:** implemented: the card's new lines, the session commands, what sessions are told, requests from
  the card's buttons to a topic's session (with the terminal in the map window only, not with kitty), and the
  page.
- **Date:** 2026-12-02.
- **Commits** (made on the branch `card-actions`): "Cards: numbered conclusions and notes, and a tail that says
  who changed an item, when and why" (34c94fa); "Commands: a session can say why, keep a debt, archive, confirm
  and restore a conclusion, and decide a note's fate" (c3738a1); "Session texts: numbered own conclusions and
  notes, nothing archived, and the new commands told once" (b3d9ee9); "Server: the card view shows numbers, who
  and why; the owner archives, restores and decides notes" (a3da31c); "Terminal: tmux can type a request into a
  topic's Claude Code session" (51db813); "Requests: the map sends a card's request to the topic's session and
  follows it until the card answers" (aeb5772); "Card: buttons ask the topic's session to check, build and sort,
  and each item says who changed it and why" (3bbe601); and the commit that adds this record and the README
  part.
- **Code:** `src/konvolut/cards.py` (the line grammar, numbering, the guard for texts, the card actions,
  `ready_card`), `src/konvolut/commands.py`, `cli.py` and `claude.py` (the session commands, their usage
  lines and the permission rules of a topic session), `src/konvolut/context.py` (what sessions are told),
  `src/konvolut/server.py` (the card view, the owner's endpoints, `POST /api/request`, `requests` in the state
  answer, `App.waiting`), `src/konvolut/delivery.py` (the requests: texts, queue, thread),
  `src/konvolut/terminal.py` (`input_box` and `TmuxTerminal.send_request`), and on the page
  `web/js/fates.js` (the short words), `web/js/components/Card.js` (buttons, request lines, the reason
  popover), small parts of `Choosers.js`, `api.js`, `icons.js`, `MapCanvas.js` and `style.css`. Tests:
  `tests/test_cards.py`, `test_commands.py`, `test_context.py`, `test_server.py`, `test_terminal.py` (with
  `tests/fixtures/fake_claude.py`, a small full-screen stand-in for Claude Code), `test_migrate.py`, and
  `tests/js/fates_test.mjs` (run by node through `tests/test_fates.py`). User-facing description:
  [Working the card](../guide/using-the-map.md#working-the-card),
  [Card commands for topic sessions](../guide/commands.md#card-commands-for-topic-sessions),
  [The card file](../guide/files-and-configuration.md#the-card-file) and
  [Updating](../guide/install.md#updating).

## Problem

A card holds a topic's conclusions, its debts and an inbox of notes from other topics. Until now the owner on
the page and the topic's session through its commands could only add items and set a debt's status (open,
done, dropped, deferred). The owner wanted the cards to be worked: a debt checked for whether it is still
needed (and closed with evidence, dropped with a reason, or kept with a reason), a debt implemented by the
session, all open debts checked in one go, every note from another topic given a fate (it became a debt, it
was taken into account, it is obsolete) instead of the owner's own "mark read", and conclusions checked and
archived when they no longer hold, so that sessions stop receiving them. For every change the card should keep
who made it, when and why, without new statuses. All of the work runs inside the topic's own Claude Code
session, which the owner watches in the terminal on the left and can argue with; there was no way for the map
to give a session a request.

## Decisions and reasons

**Who and why, not new statuses.** Statuses stay as they were: open, done, dropped and deferred for debts;
active and archived for conclusions; undecided, debt, noted and obsolete for notes. Next to the status an item
keeps who changed it last (the owner on the page, the session on its own, a check, a build), when, and why in
one line. "Checked" is not a status either: an open or deferred debt that a check kept, or a conclusion that a
check confirmed, carries a "checked" mark with its own time and reason.

**One item stays one line: a number in front, one tail at the end.** Conclusions and notes get numbers in
square brackets, as debts always had, each kind with its own numbers: a session needs a short handle to name an
item (`konvolut archive 3`), and a number reads well for the owner in the terminal. A line may end with a tail,
` · [VERB STAMP ]by WHO[: WHY]`:

```
- [6] open · 2026-11-20 09:00:00 · Write the README part. · checked 2026-12-02 10:06:00 by check: still missing in README.md
- [4] dropped · 2026-12-02 10:00:00 · Fix the door. · by check: the door was replaced in November
- [4] 2026-03-04 09:12:40 · The soil is clay: add sand. · archived 2026-12-02 10:00:00 by check: the soil test showed loam
- [3] 2026-12-01 16:50:02 · read · from kitchen "Kitchen" · Use the old tap. · noted 2026-12-02 10:00:00 by session: matches conclusion [4]
```

WHO is `owner`, `session`, `check` or `build`; WHY never holds the separator `·` (the program writes a comma
for it) and is cut at 300 characters. A debt's own stamp stays the time of its last status change, so a check
writes `checked STAMP` into the tail and leaves it; every status change replaces the whole tail. A conclusion's
and a note's stamp is part of its key (below), so their tails carry a stamp of their own: `archived` or
`checked` on a conclusion, `noted`, `obsolete` or `debt [M]` on a note. A note's status word stays `new` while
it is undecided and becomes `read` once decided, so that "read without a tail" keeps meaning what older
versions meant by it: the owner's "mark read", now counted as noted.

**No number, no tail.** A tail is read only on a line that carries a number right after the bullet. Every line
written before this change has none (except debts, whose old lines never had a tail), so each reads exactly as
before, all of its rest being text, and gets its number on the next write. The tail is the last ` · ` segment
of a numbered line and only when that whole segment reads as one, so `· by check: x · more` or a lone
`· archived` stay text.

**The program never writes a line that reads back differently.** When an item's own text ends with something
the grammar would take for a tail (typed by a person, or an old line that is being numbered), the program puts
a comma instead of the separator in front of that part, again until nothing reads as a tail (`safe_text`). For
a new item that happens before its key is made; for an old conclusion or note being numbered its key changes,
so it is delivered once more.

**Keys and fingerprints.** A key (what the delivery records say a session has seen, and the page's handle of
an item) is made, as before, from the stamp, the text and the sender (a debt's from its number), never from a
number of a conclusion or note, a tail or a status word. So numbering an old card, archiving, restoring,
checking and deciding change no key, and no session is sent anything again. A fingerprint (what makes an item
"new" for the owner) is the old one while an item has no tail, so nothing on an old card turns "new" after the
upgrade, and includes the tail otherwise, so a session's verdict shows as "new"; the owner's own clicks do not
(they are recorded as seen, as before).

**Numbers are in the file before anyone sees them.** `ready_card` reads a card and, when an item got its
number only in memory, writes the card first. The server's card view and the map's numbers, the texts for a
session and the request endpoint read cards this way, so a number shown on the page or sent to a session is
the one the file keeps. `load_card` stays a pure read for migrate and the reader. The page sends an item's key
with its number, and the server refuses a change when that number now names another item ("The card has
changed: look at it again.").

**Session commands.** `done`, `drop`, `defer` and `reopen` take `--why "one line"`; `--by check` (done, drop,
archive) and `--by build` (done) mark a verdict that answers a request, and need a reason (for a done, the
evidence); a plain command is written `by session`, and `--by owner` is refused, as the owner's changes come
from the page. New: `keep N --why` (a check kept a debt), `archive N --why`, `confirm N --why` (a check found a
conclusion still true), `restore N`, `inbox N debt [--text ...] | noted --why | obsolete --why`, and
`conclude "text" --replaces 4,7`, which archives the conclusions it replaces as "replaced by [K]" in the same
write and writes nothing when one of them is not a conclusion of the topic that holds. An option is a word of
its own (or `--name=value`), so a quoted text that merely contains `--why` stays text; `--replaces` takes
every following word made of digits, brackets and commas (`4,7`, `4, 7`, `[4] [7]`); a leftover word is
refused, since it would usually be a reason given without `--why`. A note that became a debt keeps that fate:
it is never made a second debt and is not sent back to the inbox (its debt carries on as a debt). The new
commands are in the permission rules of a topic session, and `reopen`, which was missing there, too.

**What sessions are told.** At the start of a session (and after a resume or a compaction) it gets its own
conclusions that hold, each with its number, and its undecided notes, numbered, with the instruction to decide
each one's fate at once. Other topics' conclusions come without numbers, so a session never archives its own
[N] thinking of another topic's [N], and archived ones are left out everywhere: the delivery record keeps only
the conclusions that hold, so an archived one is never sent and a restored one is sent again. Before each
message, new notes are listed only while undecided (one the owner decided first counts as delivered). The
start-up text names the new commands and says that a message starting with "Konvolut request:" comes from a
button on the card. A session started before this change keeps its old start-up text (Claude Code records it
with the session's first request and sends that record again on resume), so the delivery record now carries a
version (`"v": 2`): when the per-message hook finds a record without it, it says once, before anything else and
in under 900 characters, which commands are new and where the numbers are. When the session starts again first
(a resume, or the compaction of a running session), its start text carries the same lines, under the card's
heading.

**Requests: one mechanism, the topic's own session.** Every button that asks the session (check and build on a
debt, check all debts, check a conclusion or all of them, process the inbox) makes the map type one ready-made
line into the topic's Claude Code session and press Enter, as if the owner had typed it. Each request starts
with the fixed words "Konvolut request:", names the exact konvolut commands to run and asks for a one-line
verdict; a one-item request quotes the item's text cut to 120 characters and tells the session to read the
full text in the card first, and control characters are removed from it (they would act as keys inside the
paste). All six are one line and, for a map of ordinary size, under 800 characters, so they reach the model as
typed text rather than as a collapsed paste (a "check all" over about 40 items passes that: see the open
items).

**Typing a request into Claude Code.** `TmuxTerminal.send_request` follows what the spike below observed:

1. Look at the screen (`capture-pane -p -e`) twice, half a second apart. No input box: hold (the session is
   starting, or a dialog or a menu is open, where an Enter would answer a question or approve a permission).
   Text the owner typed in the box, or a box scrolled to the end of a longer text (even when the rows shown are
   blank): hold.
2. Leave copy mode (it would eat the Enter), only now, so that a request held for a minute does not end the
   owner's scrolling twice a second.
3. Load the text into a tmux buffer and paste it as a bracketed paste: the text stays one message and nothing
   in it is read as a key.
4. Look again after 0.3 seconds. No box: fail, nothing pressed ("a dialog or a menu opened while the request
   was being typed..."). The box must hold exactly the request (all whitespace removed on both sides, so the
   wrapping of a narrow pane does not matter; a box too short for it shows its end under a rule that says how
   much is above) or exactly Claude Code's placeholder for a long paste; anything else means the owner typed in
   that moment: fail, nothing pressed.
5. Press Enter; look again after a second. While the box shows exactly what it showed right after the paste
   (the same text, the same visible end, or the same placeholder), press Enter once more, at most twice in all.
   If it shows the request changed or among other text (its placeholder, its first or last 40 characters, or the
   first 40 characters of what the box showed after the paste: the Enter was lost and the owner typed after it),
   the request fails and nothing more is pressed. Anything else (an empty box, other text, the placeholder of
   another paste) means it was sent.

Any tmux command that fails fails the request. Escape, Ctrl+C and Ctrl+S are never sent: they interrupt the
turn, clear the box or swap the owner's draft. The input box is found by its drawing: the lowest row that
starts with the prompt sign followed by a no-break space, right under a rule of box-drawing dashes, up to the
next rule; dialogs and copies of earlier messages draw the prompt sign with a normal space, and dim text
(suggestions, "Press up to edit queued messages") is not the owner's. tmux runs in UTF-8 whatever the locale
says.

**When to send.** The delivery thread visits the topics with requests every half second. A busy session gets
a request at once: Claude Code queues it and shows queued messages to the model at its next tool result or
after the turn, together, which is what the owner wants when he piles up tasks. A session that waits for the
owner's answer to a question, a plan or a permission (the map's existing "waiting" state, now
`App.waiting`) holds it, and the card says why; the look at the screen would hold it too, as a dialog shows no
input box. The waiting state ends with the answer, an Esc, a refusal or the end of the turn, which the map
already reads from the session file, and then the request goes. A topic without an open session has
it opened at once (no dwell: the owner asked; in the background when he has moved on), once per request, and
gets the request when the box shows; it fails when the session is not open 30 seconds later. While the
terminal does not answer, nothing happens; after 30 seconds the held requests fail and the sent ones stay.
Every visit of a topic runs inside its own error handling: an error is logged and shown in the message bar, a
request being typed goes back to held, and the thread goes on.

**States, and when a request is finished.** A request is `held` (queued, opening, asking, no_box or draft),
`sending` (set under the delivery lock before the terminal is called, so it can be neither withdrawn nor
forgotten while it is typed) or `sent`. A held request is made again from the card right before it is typed, so
it names the items as they are then; when it has nothing left to do (the owner decided the only undecided note
himself, or the item's number now names another item), it is removed and the message bar says why. A sent request
stays, and the same request is refused, until every item it names carries a verdict written after the request was
typed: its fingerprint differs from the one taken then, or the item is gone. The items are the debt or conclusion
of a one-item request, and for the others the open debts, the conclusions that hold or the undecided notes listed
when it was typed. That is why a conclusion that a check finds still true gets the `confirm` mark: every check
leaves a trace. A sent request also ends when the session closes, or when the owner forgets it (the session keeps
it); a held one can be withdrawn. A failure removes the request and says why in the page's message bar, where a
failed session start is shown too. Requests live in memory only: a server restart loses the held ones, and the
sent ones are already inside Claude Code. A check of one debt is refused while all open debts are being checked.

**The page.** Each item's head says who changed it last and when in short words ("dropped · by check · 2 Dec",
"checked 2 Dec", "archived · manually · 2 Nov", "became debt [11] · by session · 2 Dec", "done · 2 Mar" for one
closed before this was recorded), made by `fates.js`, which has no imports so node tests it as it is. With a
reason the words are a button that opens the browser's own popover with the reason and, under it, who and the
full time; it is placed as the link form's lists are, keeps the keyboard on its button and closes on Esc, an
outside click, a second click, a scroll, or a change of tab or topic. The owner's own changes work with either
terminal: done, drop, defer and reopen; archive and restore (archived conclusions in a folded list); make a
debt, noted, obsolete and back to inbox (none on a note that became a debt). The Inbox, its tab count and the
map's tooltip count undecided notes; the Conclusions tab counts the ones that hold. The request buttons are
drawn only with the terminal in the map window and a server that knows requests: "check all" on the Debts
column, "check" on each open or deferred debt and "build" on each open one, "process" on the Inbox (it reads
"processed" and does nothing with no undecided note), "check all" and "check" on conclusions that hold. A line
beside a button (under the heading for a whole column) shows the request's state, with a small button that
withdraws a held request or forgets a sent one. A button that cannot act says why in its tooltip and does
nothing; it is marked unavailable for screen readers (`aria-disabled`) rather than disabled, because a disabled
button drops the keyboard to the page, as the settings panel found before. While the card on screen is still
the previous topic's, the column buttons and the request lines are inert with the lists. After a request is
taken the page polls at once, and after withdrawing or forgetting one the keyboard goes back to the button that
made it.

**Not with kitty yet.** `Terminal.takes_requests` is true only for tmux: the endpoint refuses the kitty
terminal, and the page draws no request buttons there. kitty can type text (`kitten @ send-text`), but what
makes typing safe is the look at the input box, and kitty's screen text would need its own reading; the spike
did not try kitty.

**Rollout.** Hooks and session commands run the checkout's code, so they change at the update; a running map
server keeps its code until it is restarted. An older server reads a numbered conclusion or note with its
number and stamp inside the text, and an older page's "mark read" on such a note writes a line the new code
reads as a different note. So the order is: stop every map's server (the server only: tmux, ttyd and the
sessions stay), update, start the servers again and give each map its current topic back, then reload the
pages. [Updating](../guide/install.md#updating) gives the same advice to anyone.

## The evidence for the delivery recipe

Before the plan, a spike tried how text can reach a live Claude Code session in tmux (Claude Code 2.1.334,
tmux 3.5a, a small model, with the map's own tmux configuration, sessions started as the map starts them,
and hooks that logged every event; delivery was proven from the session files). What it found:

- A bracketed paste (`load-buffer`, `paste-buffer -p`) and an Enter deliver a text of up to 4 KB as one user
  message, with quotes, backticks, `$`, backslashes, letters of other alphabets and emoji intact, to an idle
  session, to a busy one and with or without a client attached. The pane target must be written `=name:`.
- A busy session queues it: the model sees it at its next tool result in the same turn, or after a turn without
  tool calls as a new message. Several requests stay separate messages, in order, and a busy model sees them
  together.
- While a permission dialog is open, the Enter approved the pending command and the text was lost; in a
  question dialog the text became the owner's answer. Choosing "No" or pressing Esc in such a dialog runs no
  hook at all; only the session file shows it (the map's waiting state already reads it there). The
  notification hook comes 6 seconds late. Hence the hold while waiting and the look at the screen.
- In the first half second after launch the text lands in the box but the Enter is lost; the input box on
  screen is the signal that the session can take text.
- The owner's unsent text merges with a pasted request into one message. Claude Code's own stash (Ctrl+S)
  avoids that, but it has one slot (a second stash loses the first) and on an empty box it restores instead.
- A paste of 4 or more lines or about 800 or more characters is collapsed into a placeholder in the box and
  reaches the model wrapped as a paste; the model followed such requests in every trial.
- Typed keys (`send-keys -l` with Alt+Enter between lines) arrive unwrapped, but an Enter right after a long
  burst was lost without a pause, `@` opens a file-completion menu, and digits might answer a dialog.
- Copy mode eats the Enter (the paste itself arrives); leaving copy mode first fixes it. A text that starts
  with `!` runs as a shell command, so requests start with a fixed English word.
- The input box is a rule, a row starting with the prompt sign and a no-break space, and a closing rule; the
  owner's text is plain, suggestions and placeholders are dim, and dialogs and copies of past messages use the
  prompt sign with a normal space.

## What review changed

The plan was reviewed by Codex, Grok and DeepSeek before any code was written. In plain words:

- **No number, no tail, and the guard.** The plan read a tail on any line; review made it read only on numbered
  lines, so no line written before this change can be misread, and added the guard that keeps a text which
  ends like a tail from reading back as one (tested for a new item and for an old line being numbered). A kept
  debt keeps its stamp and gets `checked STAMP` instead of a new stamp; a deferred debt can be checked and stays
  deferred; a confirmed conclusion gets a `checked` tail too.
- **Numbers written before they are shown**, and the page naming items by number and key, so a number never
  points at another item after a hand edit.
- **Finished by the card, not by turn marks.** The plan ended a sent request with the session's next stop mark
  or after 30 minutes. A request queued behind other work would have looked answered early, so a request now
  ends only when the card shows a verdict on every item it names (or the session closes, or the owner forgets
  it), and `konvolut confirm` was added so that a check of a conclusion that holds leaves a verdict.
- **A separate "sending" state** set under the lock, error handling around every visit so the thread never dies,
  and time limits for a terminal that does not answer and a session that does not open.
- **Enter only after a look that shows the request in the box,** at most two Enters, and any failing tmux command
  a failed request. The first draft of the plan pressed Enter 0.3 seconds after the paste without looking.
- **The whole box is compared with the request** (whitespace removed), so text the owner typed in that moment is
  never sent with it.
- **Running sessions learn the new commands once** through the version in the delivery record.
- **One-item requests tell the session to read the item in the card,** and quote only its first 120 characters.
- **The page:** request controls inert while the card on screen is stale, the single debts' check off while all
  are being checked, no "back to inbox" for a note that became a debt, check on deferred debts, and the forget
  button on a sent request.
- **`--replaces` takes all its numbers,** however they are spaced.
- **Rollout:** servers stopped before the update rather than restarted after it, so no old server reads new
  lines.
- Kept against review: the owner's "noted" and "obsolete" on the page take no reason, and done or dropped debts
  get no "check" (they have "reopen").

While building, a few things were settled that the plan did not foresee: a request longer than the box shows
only its end under a "more above" rule, and this end is accepted; colour codes are not taken for dim text;
copy mode is left only right before the paste; control characters are removed from quoted texts; a check of
one debt is refused by the server while all are being checked; and the buttons that cannot act use
`aria-disabled`.

## Rejected options

- **A card-level format marker** (a flag in each card, with the old parser kept for cards without it): "no
  number, no tail" plus the guard protects each line the same way, without two parsers.
- **Numbers at the end of the line,** so an older server would still read the start of each line: the rollout
  never lets an older server read the new lines, and numbers in front follow the debts' existing rule.
- **Keys as handles, with the reason on an indented line under the item:** no line would change, but the
  handles (`c3f2a1b9c0`) are unreadable for the owner, an item of two lines breaks the one-item-one-line rule the
  parser, migrate and the session texts rely on, and an older program changing the item would leave the
  detail line behind.
- **Finishing a request by turn marks** (the session's next stop after the request, or a timeout): wrong for a
  request queued behind other work; the card is the record that counts.
- **Claude Code's stash (Ctrl+S) for the owner's draft:** it has one slot, so it can destroy an older stash, and
  on an empty box it restores instead of stashing. A draft holds the request, with the reason on the card and
  the withdraw button.
- **Typing the request as keys** instead of a paste: an Enter after a long burst can be lost, `@` opens a menu,
  and digits can answer a dialog.
- **kitty without the look at the input box:** typing blind into a dialog approves a permission or answers a
  question.
- **The page reloading itself when its files change** (a signature of the page's files in the state answer):
  dropped from this work; the update advice in [Updating](../guide/install.md#updating) reloads the page by hand.

## How it was checked

The test suite covers the line grammar (every example line round trip, the old lines field by field against
the old key formulas, the first write of an old card numbering its items with keys and fingerprints unchanged,
the tail rules, the guard, the known residue below, and what main's parser makes of the new lines), every
command and each of its errors, the session texts (start, per message, the one-time update note under 900
characters), the server's card view and the owner's endpoints (the old note endpoints included, for an open
older page), the delivery against a stand-in terminal (typed into an open session, held while the session asks,
a closed session opened, a draft held and withdrawn, order, refusals, failures, an error inside a visit), the
six texts (one line, the prefix, the commands, under 800 characters), the reading of the input box from
captured screens, the recipe against scripted screens (Enter only on a box that holds the request, a failing
tmux command), and a real tmux with the stand-in program: special characters arrive once and whole, a long
request wrapped in the box is recognised, a draft and a dialog hold, copy mode does not eat the Enter, typing
or a dialog right after the paste presses nothing. Node checks `fates.js`.

By hand, with a real Claude Code session on a throwaway map: a check of a debt, a check of a conclusion, a
check of all debts made while the session was asking a question (held until the question had the owner's own
answer, then sent), a check held by a draft and by the owner scrolling, a build on a topic whose session was
closed (opened, then sent), and a check of all conclusions together with processing the inbox; each request
reached the session once and whole, and each verdict reached the card with its reason. The first try, on a
session that had just started, failed safely: nothing was pressed and the message bar said why. The page was
checked with scripted headless Chromium on a throwaway map with a stand-in terminal, in the light and the dark
scheme and on a kitty map (no request buttons): every control appears, hides and becomes unavailable by its
rule, the popover opens by click, Enter and Space and closes by Esc and an outside click, and the keyboard alone
reaches everything.

During the plan review, the owner's real cards were read by the old parser and by the new grammar: no line
was read differently. The same comparison of the test suite's old-style cards with the code as built (six
cards, 32 items) found no difference; 22 of their item lines get their numbers on the next write.

## Later: a session is told what stops holding

Added 2026-12-02 in two steps: "Session texts: a session is told when a conclusion or debt of a topic it sees
stops holding" (cacfeae) and "a withdrawal counts as told exactly when its whole line is printed, also around
the size cut" (0fb0ba6) on main; then, on the branch `told-when-stops`, "a session is told what someone else
changed on its own card, and its commands acknowledge their own changes" (3446c0d) and the commit that adds
`konvolut read --card` and this section.

**Problem.** A session was never told that something it had received stopped holding: a conclusion of a topic
it sees archived or replaced, a debt there closed or deferred, or a change the owner made on its own card on
the page. It kept acting on the old state until it started again, and even then the fresh card only left the
item out.

**Push, plus a command to look.** The texts the map already sends before each of the owner's messages, and at
a resume or a compaction, now also name what stopped holding in the topics a session sees (who, when, why; for
a replacement that holds, its text) and what someone else changed on its own card (archived, restored, added,
closed, deferred, reopened, reworded, a deferral whose date has passed, a note decided or undecided again).
`konvolut read [TOPIC_ID] --card` shows all that holds now, as the asking session may see it (see
[session-reader.md](session-reader.md#later-the-card-view---card)); the texts point to it instead of the card
files.

**The delivery record** (`run/delivered/<topic id>.json`, version 3) keeps, per topic the session sees, the
keys of the conclusions that hold (`c`) and, under "sees everything", the open debts (`d`), each debt as its
number with a short hash of its wording, so a debt reworded under the same number, or a number used again, is
named once in one line that says how it reads now (the record takes the new wording at once and keeps the
older ones until that line is printed, so a line a cap or the size cut held back follows later with the wording
the debt has then, and all older wordings of one number are one line); an entry of an older version (the
number alone) matches by number. `n` keeps the incoming notes' keys and `o` the own card's conclusions that
hold, open debts and undecided notes. A record of version 2 or without a version is told once what the
session now hears and the `read --card` command (and, before a message, to run it once, since the owner's
earlier changes were never reported); its first text names nothing about the own card.

**Told only when printed.** A key leaves the record, or a key that entered the own card goes in, exactly when
the whole line that names it is in the printed text. What a cap or the final size cut leaves out stays and
follows with the next message; a line printed before the cut is not repeated, and a restore made in between
is news.

**One lock.** Every read-change-write of a record (the two hooks, the commands' acknowledgement, and `read
--card` from reading the cards to noting what it printed) holds one lock file in the delivered folder; each
waits for it at most 3 seconds. It is taken before the cards' lock, never inside it. A hook that cannot get it
says nothing and changes nothing, so the next message tells all of it.

**The commands acknowledge their own changes.** After a session command succeeds, exactly the items it changed
(and, for `conclude --replaces`, the conclusions that the same write archived) are put into `o` or taken out
of it by their resulting state. Not two snapshots of the card around the command, and not a rewrite of `o`
from the card: either would swallow a change the owner made meanwhile. When the record cannot be written, the
command still answers and says on a second line that the change may be mentioned again; the exit code stays 0.

**Rejected.** Pull only (the owner's first idea): a session does not know when to look, and reading every
neighbour before each answer costs tokens and is forgotten. Keeping the texts of delivered items in the
record, to quote a line deleted by hand: rare, and one counting line is enough. Waking an idle session when a
neighbour drops a conclusion: a separate, untested mechanism; the news waits for the owner's next message, as
new conclusions always have.

**Deferred.** A link switched off and on again while a conclusion was archived in between is not reported (the
session is told that it no longer sees the topic, and later gets the list that holds). The session's `inbox`
command does not refuse a note the owner has already decided as noted or obsolete (only one that became a
debt); the session is told of the owner's decision with the next message.

## Open items and risks

- **Claude Code's drawing.** Finding the input box depends on the rules, the prompt sign with a no-break space
  and dim suggestions. A version that draws them differently makes requests wait ("no input box") rather than
  go astray; it would send wrongly only if a dialog drew the same structure.
- **A dialog in the last moment.** A dialog that opens between the last look and the Enter (a busy turn calling
  AskUserQuestion) would get the Enter. The look is right before the Enter, so the window is a few
  milliseconds; it cannot be closed without support from Claude Code.
- **The owner typing at the same moment.** Text typed before the last look fails the request; keys typed between
  that look and the Enter would be sent with it.
- **An edited request after a lost Enter.** Telling a request the owner edited from a sent one is best effort: it
  looks for the request's first and last 40 characters and the start of what the box showed after the paste. If
  the owner changed all of them within that second, the request is reported sent while it is still in the input
  box, where the owner sees it.
- **A request taller than the input box** (a short terminal window, about 30 rows or fewer, or a session the map
  opened in the background, which tmux makes 80 by 24) is checked by its visible end only, after the box was seen
  empty twice just before the paste. If the owner types into that session in the few hundredths of a second
  between that look and the paste, those characters are sent with the request. Measured with Claude Code
  2.1.334: at 62 rows the whole request is visible down to 51 columns. Refusing to press Enter there instead
  would leave every long request unsent in short windows.
- **A debt is its number.** The page's check for a stale item compares keys, and a debt's key is its number, so
  a debt whose text was replaced by hand under the same number in the half second before a click is acted on as
  that number.
- **Twin conclusions.** Two conclusions with the same date and text share a content key, the second with a
  suffix. If the first is deleted by hand while a request about it is sent, the second takes over its key and
  fingerprint, so the request stays until the owner forgets it.
- **Cost of the fate instruction.** Every new note asks the session to decide its fate at once, which spends
  tool calls in the middle of unrelated work. Saying it only at the start of a session and relying on
  "process" is a two-line change in `context.py`.
- **A model that ignores a request** leaves its line on the card until the owner forgets it or the session
  closes; so does a build the session could not finish.
- **Long lists.** A "check all" over about 40 items passes 800 characters and arrives as a collapsed paste; the
  model followed such pastes in every spike trial, and the Enter check accepts the placeholder.
- **One-time effects of numbering.** An unnumbered line in Conclusions or the Inbox whose text starts with
  `[4] ` reads 4 as its number. An unnumbered conclusion or note whose text ends like a tail gets the guard's
  comma when it is numbered, so its key changes and it is delivered once more.
- **A dated debt text.** A hand-written debt line without a status whose text starts with a date
  (`- [1] 2026-03-01 · Renew the certificate`) takes that date as its stamp once the program rewrites the line.
- **Updating without the restart.** An older server reads numbered conclusions and notes wrongly, and its page's
  "mark read" or "make a debt" on such a note damages the line ([Updating](../guide/install.md#updating) says to stop the
  server first). A rollback would need a script that takes the numbers and tails off conclusion and note lines; none
  was written.
- **Permissions.** A session not in bypass mode asks once for each new command until it is started again with
  the new permission rules; while it asks, further requests to that topic are held.
- **Reading a card can write it:** `ready_card` writes a card whose items got numbers only in memory, on the
  first read by the server, a hook or a request. An editor that has the card open sees it change once.
- **migrate's "already in the card" check** compares texts. An imported conclusion or debt whose text ends like
  a tail is written with the guard's comma, so that check no longer recognises it; a later import still skips
  it, because the import record keeps the keys of what it added.
- **No browser test in the suite** (a project rule): the page was checked by scripts outside it, and a later
  change to the card needs the same check again.
- **Found while checking, not changed:** when reading a card takes longer than the half-second poll, the page
  asks for it again on every poll and drops the older answers, so the card never appears. Real reads are fast.
- **Not done:** kitty; requests that survive a restart of the server. Telling a session that something it
  received stopped holding, and what the owner changed on its own card, was added later: see
  [Later: a session is told what stops holding](#later-a-session-is-told-what-stops-holding) and
  [Links between topics](../guide/using-the-map.md#links-between-topics). **Not established by the spike:**
  the start screens of a long resumed session, the plan-approval dialog, and other Claude Code versions.
