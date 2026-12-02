# Reading a topic's own conversation: konvolut read

- **Status:** implemented. The helpers block in the card's Conversation tab and access to the
  conversation a project grew from are open (see "Open items").
- **Date:** first plan 2026-11-28, second plan and implementation 2026-11-29.
- **Commits on main:** `c0538c9` (Add konvolut read: a topic's own conversation and its helpers,
  page by page), joined to the main line by the merge `3103e36`.
- **Code:** `src/konvolut/reader.py` (command, access rule, paging), `src/konvolut/sessions.py` (all
  knowledge of the session files, including helper files), `src/konvolut/context.py` (hook texts, and
  the texts of the `--card` view),
  `src/konvolut/claude.py` (the command is allowed without a prompt). Tests: `tests/test_reader.py`.

## Problem

A link in mode "sees everything" (`full_history`) gave the neighbouring session only the path of a
history file: a one-time split of an older conversation, frozen at the moment it was made. New
messages in the neighbour's own session, and everything its helpers (subagents) did, were invisible.
A topic's own session had the same gap for its past: after a compaction, what was said before it was
gone from the session's context.

## Decisions and reasons

**1. Point to the original files and read them on demand.** Konvolut does not copy conversations.
A thin reader reads Claude Code's own session file of a topic, and the files of that session's
helpers, when a session asks. Copies would drift from the original and double the data; the original
is always current.

**2. One command, three views.**

```
konvolut read [TOPIC_ID] [--turns A[-B]] [--grep TEXT] [--since YYYY-MM-DD] [--page N]
konvolut read [TOPIC_ID] --agents [--grep TEXT] [--page N]
konvolut read [TOPIC_ID] --agent AGENT_ID [--grep TEXT] [--page N]
```

The topic defaults to `$TOPIC_ID`, which every topic session has.

- **Conversation** (default): every turn of the topic's own session, read by the same parser the
  card's Conversation tab and `migrate` use, so there is one definition of a turn. A turn is the owner's
  message (with messages typed while the agent worked) and the agent's final answer (with later
  reports after background work). Turn numbers are positions in the whole file, so they stay the
  same under any filter. Turns an import wrote are marked "imported from an earlier conversation". In
  a turn that starts with an automatic summary after a compaction, only the summary text is replaced
  by one marker line; queued messages and the answer of that turn are shown as in any turn.
- **`--agents`**: one entry per helper of the session (ordinary helpers and the helpers of workflow
  runs), oldest first: id, time, kind, description, number of tool calls, and the start of the
  final report.
- **`--agent ID`** (the id or a unique prefix of at least 4 characters): that helper's task, its
  texts in order, one line per tool call (no tool results), messages sent to it while it worked, and
  its report (the text after its last tool call, or the result of a structured-output call).

**3. Helpers have a parser of their own.** The owner-turn parser skips side-chain records (records
Claude Code marks as belonging to a helper rather than to the main conversation), and every record
in a helper file is one, including the helper's task. Helper files are therefore read by a
separate function that keeps side-chain records, intermediate texts and tool-call lines. Both live
in `sessions.py`, the only module that knows the file format.

**4. Pages that always fit and lose nothing.** Claude Code (2.1.332) shows at most 30 000 bytes of a
command's output inline. A page is therefore at most 24 000 bytes of UTF-8, its header line
included (budgeted in bytes, because letters of many alphabets take two or more bytes). A turn that
fits on a page is never split; a longer one is split at line breaks, and a longer line between whole
characters. Joining the bodies of all pages gives the text back exactly, so any part of any turn is
reachable. Page 1 is the oldest; without `--page` the newest page is shown. Every page names the
exact commands for the previous and the next page, including the map option when the command would
not find the map by itself.

**5. A soft access rule.** In a topic session (`$TOPIC_ID` set), the target must be the session's own
topic or a topic it links to with "sees everything"; otherwise the answer is one plain line. In the
owner's own shell every topic can be read. This keeps the link modes meaningful; it is not a security
boundary, and the documentation says so.

**6. Sessions learn about the command from the texts that reach them.** Claude Code keeps a session's
start-up text from its first start and sends that old text again on resume, so a hint placed only
there would miss resumed sessions. The hint is therefore in the text of the session-start hook
(every start, resume and compaction): one line for the topic's own conversation, one per "sees
everything" link. When a link changes to "sees everything" in the middle of a session, the
per-message text carries the same line. The start-up text mentions the command once as well.

**7. Allowed without prompts, nothing more.** `read` is one of the session commands a topic session
may run without a permission prompt. No read permission for Claude Code's projects folder is added.

**8. Robust reading.** Files are read line by line (they can be hundreds of megabytes); unreadable
lines and unknown record types are skipped; a file being appended to yields what was there. Every
error is one plain line, never a traceback.

## How the build differs from the first plan

The first plan was written for an earlier two-file prototype. By the time of the build, the session
parser had already moved into `sessions.py` (shared by the panel and `migrate`), the command was
named `konvolut read`, and all texts had to be in English. Paging by `--last N` or `--from K
--count M` became `--turns A-B` for selection plus `--page N` for pages, and the cap of about 40 000
characters became the byte budget above. The helpers block in the panel (step 4 of the first plan)
was split off as a separate item and has not been built.

## Rejected options

- **Copying new messages into history files.** The copies would drift and double the data.
- **Letting sessions read Claude Code's projects folder directly.** It would expose every session of
  the project, not only the linked topics, and spread knowledge of the file format into prompts.
- **A cap in characters.** About 40 000 characters of text in a non-Latin alphabet exceed Claude
  Code's inline limit in bytes.
- **Paging by whole turns.** A single turn larger than a page would be unreachable or cut.
- **Reusing the owner-turn parser for helpers.** It drops side-chain records, so a helper's task
  would be lost.
- **Folding a whole summary turn into one line.** Compaction during a task attaches the rest of the
  task to the summary turn; folding it would hide messages and answers for good.
- **A hard access boundary.** Not a goal: the owner's shell reads everything, and the rule only keeps
  link modes meaningful.

## What review changed

Review of the first plan (three findings, all applied):

- helper files need their own parser that keeps side-chain records (decision 3);
- the hint must reach resumed sessions and sessions whose link changed mid-way (decision 6);
- a single oversized turn needs defined, lossless paging (decision 4).

Review of the second plan (two findings, both applied):

- pages must be budgeted in UTF-8 bytes including the header, because a character cap can exceed
  Claude Code's 30 000-byte inline limit;
- in a summary turn only the summary text may be replaced; the queued messages and the answer stay.

Review of the implementation (two defects, both fixed):

- the printed next-page command left out the map option, so following it in the owner's shell could
  read another map; the page commands now name the map when needed;
- impossible dates such as `--since 2026-02-30` were accepted; they now give the one-line error.

## Later: the card view, `--card`

Added with the change that tells a session when something it received stops holding (see
[card-actions.md](card-actions.md#later-a-session-is-told-what-stops-holding)).

```
konvolut read [TOPIC_ID] --card [--page N]
```

**Why.** The hook texts show the latest items of long lists and used to point to the card files for the
rest. Since the card actions, a card file also keeps archived conclusions, closed debts and decided notes,
and it shows a neighbour's debts whatever the link. `--card` prints only what holds now, as the asking
session may see it, and the hook texts now point to it.

**What it shows.** For the session's own topic (the default): every conclusion that holds and every open
debt with their numbers and whole texts, the undecided notes, one line that counts what is archived, closed
or deferred, or decided (with the card file's path), and then what the topic sees in other topics exactly as
its session start text shows it: the same function builds that block for both. For a linked topic, what
the link shows, in full: under "sees everything" its conclusions that hold (without numbers, as everywhere
for another topic), its open debts and the lines about its conversation; under "only conclusions" its
conclusions and a line saying that its debts are not shown; under "occasionally looks in" what it is about
and the card file's path.

**Who may ask.** A session asks for its own topic and for any topic it has a link to, in any mode (the
conversation stays limited to "sees everything"); without a link the answer is the same kind of one plain
line. The owner's shell sees every topic as under "sees everything". `--card` takes only `--page`.

**Pages.** The same pages as above, one piece per line, but the first page is the default: the own
conclusions come first. The page commands keep `--card`.

**It counts as received.** When a session asks, the other topics' conclusions and debts whose lines are on the
printed page are added to its delivery record. The record's lock is held from before the cards are read until
then, so a hook that comes in between waits: it cannot name an item that stopped holding and then see it put
back. Nothing is taken out but the entry of a debt's older wording when the page shows the debt whole under
the same number (`read TOPIC --card`). The own topic's view shows the linked topics' items cut, as a session
start text does, and a debt reworded past the cut looks the same there: a debt that the record has in another
wording is left as it is, so the next message names the reword. Nothing happens before the session's first
delivery. So an item first seen here is not sent again as new with the next message, and the session is told
when it stops holding. The own topic's items are not added: the owner's changes to them are still announced.
The owner's shell adds nothing. When the record cannot be written (its lock stays busy, or the write fails),
the page is shown all the same (made without the lock when it stays busy), with one more line saying that
Konvolut could not note what was shown, so these items may be sent again as new.

## Open items

- **Helpers in the Conversation tab.** A collapsed "Helpers (N)" block under the topic's messages in
  the card's Conversation tab, with descriptions and final reports; the server would return the same
  list as `--agents`. Not built.
- **The conversation a project grew from.** Reading the earlier conversation a map was made from is
  not covered by this command; it reads topics' own session files only.
- **Not in scope:** several session files per topic, caching, and speed-ups for sessions with
  hundreds of helpers.
- **Format dependence.** Like the Conversation tab, the reader follows Claude Code's undocumented
  session format; a change there has to be followed in `sessions.py`.
