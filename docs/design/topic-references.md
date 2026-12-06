# Referring to a topic in a message: `#id`

- **Status:** implemented, tested, and tried in a live Claude Code session (2.1.337) on a test map.
- **Date:** 2026-12-04.
- **Commits:** `d58274b`.
- **Code:** `src/konvolut/claude_mod/` (the Claude Code mod: `.claude-plugin/plugin.json`, `hooks/hooks.json`,
  `hooks/register.ts`, and its tests `hooks/register.test.ts`), `src/konvolut/claude.py` (the copy in the map's
  run folder and `--plugin-dir`), `src/konvolut/context.py` (`parse_refs`, `refs_text`, the grants, the prompt
  hook), `src/konvolut/reader.py` (`grant`, the access rule, what a `--card` view notes), `src/konvolut/config.py`
  (the two run folders). Tests: `tests/test_refs.py`, `tests/test_claude_mod.py` (which also runs `claude plugin
  validate` and `claude plugin test` on the mod), `tests/test_reader.py`. User-facing description:
  [Referring to a topic in a message](../guide/using-the-map.md#referring-to-a-topic-in-a-message),
  [Reading a topic's conversation](../guide/commands.md#reading-a-topics-conversation) and
  [Reading a topic's card](../guide/commands.md#reading-a-topics-card).

## Problem

In Claude Code, `@` in the input box opens a list of files to refer to. The owner wanted the same for the
map's topics: type `#`, pick a topic from a list, and have the session take that topic into account for the
message, ideally choosing how much of it, in the words the links use: all, conclusions, sometimes.

## Decisions and reasons

**1. A reference acts on its message only (the owner's decision).** `#garden:all`, `#garden:conclusions` and
`#garden:sometimes` give the message what a link of that kind would show; no link is made or changed. A plain
`#garden` is a one-off mention: what this topic's link to Garden shows, or Garden's conclusions when there is
no link. The other choice, a reference that makes or changes the link, was not taken: links stay a decision
made on the page.

**2. The list is a Claude Code mod; the meaning is a hook.** Claude Code 2.1.292 and newer has mods (function
hooks written in TypeScript and run by Claude Code itself). Its event `prompt.autocomplete` fires for the word
at the cursor as the owner types and lets a mod add rows beneath Claude Code's own. The mod (`register.ts`)
answers words that start with `#`: it reads the map's `state.json` (the map folder and the topic come from
the session's environment, `KONVOLUT_HOME` and `TOPIC_ID`) and offers the other topics, those whose id starts
with what was typed first, then those whose short or full name contains it, each with what this topic sees in
it. A whole id is offered its three kinds; taking a row writes its text over the word, and Claude Code asks
again for the new word, so taking `#garden` shows the kinds next: a pick in two steps that a space ignores.
`#` alone (a Markdown heading) lists every topic until a space ends the word. Any failure gives no rows.
What a reference attaches is decided by the UserPromptSubmit hook from the submitted text, so a reference
typed by hand works in any session, with or without the mod, and `#` has no other meaning in Claude Code's
input box since its memory shortcut was removed (2.0.70).

**3. The mod ships with Konvolut and is given to each session.** Nothing is installed in Claude Code.
`write_session_files` keeps a copy of the mod's three runtime files in `run/claude-mod/` (its test stays in the
repository), and every session, new or resumed, in either terminal, is started with `--plugin-dir` on that
folder. A file is written only when its content differs: every running session watches the folder and reloads
the mod on a change, and they all share it. What a session writes there itself (its type declarations, in
`.claude-plugin/types/`) is left alone.

**4. The forms.** A reference is `#`, a whole topic id, and optionally `:` and a kind. It does not count right
after a letter, a digit, `_`, `/`, `#`, `=`, `?`, `&` or `\` (a word, a web address's fragment or query, a
heading's `##`, an escaped `\#`), and an id that runs on into more letters or digits is none (`#gardens`). Ids
are matched as written, in lower case, as the list writes them: a hand-typed `#Garden` is not a reference. The kind is read in any case; another word, or one
that runs on (`#garden:all2`), leaves a plain reference. The session's own topic and ids not on the map are
ignored. Several references to one topic in a message: the one that shows the most counts.

**5. What the message carries.** One section before the usual "new since the previous message" text: a
heading per topic, what the topic is about, and, as a link of that kind would show it, its conclusions (and
under `all` its open debts, the archive of its conversation from before the map and the `read` command for its
conversation), then the command that shows all that holds there. Under `sometimes`, only what it is about and
where its card is. The heading says which kind applies and why (the kind written, this topic's own link, or
no link).

**6. A grant lets `konvolut read` follow the message.** A text cut to fit points to `konvolut read ID --card`,
and `all` promises the conversation, so the session must be able to run those even without a link. The
prompt hook writes `run/refs/<topic id>.json` with the kind of every topic the message refers to. `read ID`
(the conversation) is allowed under an `all` grant; `read ID --card` shows the topic as the more seeing of the
link and the grant would. A grant never goes beyond what the message gave, and never narrows a link.

**7. The grant ends with the next message after the answer, whatever fails.** The first thing the prompt hook
does, before it opens the map (its configuration included), reads a card or takes the lock of the delivery
records, is to remove the previous message's grants; only the grants of the current message are written then,
before anything is printed. An unreadable `config.json` or `state.json`, a card that cannot be read, or a busy
lock therefore never leaves an old grant behind. One exception: a message the owner sends while the agent is
still working on the previous one, which Claude Code queues while running its prompt hook at once. The turn
still running may need the previous message's grants (reading the conversation is the point of `all`), so then
they stay, and the new message's references are added to them (the most seeing kind of each topic). The agent
is still working when the map's mark of the owner's last message is newer than its mark of the last finished
answer (run/activity/, the marks the map already keeps) and the session file shows no interrupt (Esc) after
that message: Esc ends a turn without any hook, and the map's "working" ring follows the same rule. A mark
that is there but cannot be read counts as "not working", and the grants go. The current message's grants are
written only after its text is made, so a text that fails adds none to those a running turn keeps.

**8. Nothing is counted as delivered.** The items a reference shows do not go into the session's delivery
record, so the session is not told later when they stop holding: a reference is not a link, and for a topic
it does have a link to, its items keep arriving as the link has them. For the same reason a `--card` view
notes only what the session's link itself shows (under "sees everything" conclusions and debts, under "only
conclusions" conclusions, otherwise nothing), and a topic only a grant lets it read is not noted at all, and
gets no line that says it could not be.

**9. Size.** Claude Code cuts a hook's text at 10 000 characters, and Konvolut keeps its texts under 9 000. The
references take at most 4 500 of them, and the "new since" text fits in what they leave (the delivery
accounting of that text is unchanged: what its cut leaves out comes with the next message). Every topic always
keeps its heading, what it is about and its commands; the lists share what is left, shortened as the other
texts shorten theirs, and are left out when even the shortest do not fit. Only with more topics than even
their short blocks fit for (about 15 or more) is the section cut: after the last whole topic, with a closing
line that lists the ids of the rest and the command that shows each.

**10. Each part fails alone.** In the prompt hook, the grants are removed first, the hook's input is read once,
the map's time mark is left as before, the references are made and printed in their own guard (a failure is
logged, removes the grants just written unless the agent is still working, and prints nothing), and then the
"new since" text is made under the lock as before. A busy lock silences only the second part.

## What review changed

The plan was reviewed before it was built; these changes came from that review:

- The kind is read in any case (`#garden:All`), and any other word leaves a plain reference.
- Every reference gives a grant, not only `all`: without it, the command a shortened section points to would
  be refused.
- A `--card` view seen through a grant notes only what the link itself shows; one with no link notes nothing.
- The ranking of kinds is the map's own (everything, then conclusions, then sometimes), used both for several
  references to one topic and for link against grant.
- The size limit of the "new since" text became a parameter, so that its own cut and the delivery accounting
  that follows the cut work against the smaller room.
- The order of the prompt hook's steps and the separate guard of the references (decision 10).

The code review (three rounds) and a live check with a real Claude Code session then changed:

- The previous grants are removed before the map's configuration is read, so a broken `config.json` cannot
  keep them.
- A message sent while the agent is still working keeps the grants of the turn in progress (decision 7): the
  live check found that a queued follow-up message took away the access the running turn needed. The third
  review round added that a turn stopped with Esc counts as finished, that an unreadable end-of-answer mark
  does not keep the grants, and that a failed text adds no grant.
- A section cut for size ends after the last whole topic and lists the ids of the rest; `sometimes` topics
  shorten their names too.
- `#` right after `=`, `?`, `&` or `\` is not a reference (a web address's query, an escaped `#`).

## How it was checked

`tests/test_refs.py` covers what counts as a reference (ids on the map only, the own id, words, web addresses,
headings, kinds in any case, words that run on, several references to one topic), the section for each kind
and for a plain reference with and without a link, long lists shortened, twelve topics under `all` with long
lists (every heading and command kept, the lists left out), thirty topics (cut after the last whole topic,
the ids of the rest listed), a message sent while the agent works (the grants of its turn kept), the
prompt hook through the command line (the section before the "new since" text, the whole under 9 000
characters, the map's links and the delivery record unchanged, the grants written and gone with the next
message, a section also when nothing is new or before the first record), a "new since" text cut to the room
the section leaves and the cut part arriving with the next message, the grants removed when the lock is busy,
when `config.json` or `state.json` cannot be read and when a card cannot be read, and `read` before, under and
after each kind
of grant, with what a `--card` view notes. `tests/test_claude_mod.py` checks that every session, new or
resumed, gets `--plugin-dir` with the copy, that the copy is the repository's and is not rewritten when
nothing changed, and runs `claude plugin validate` (no errors, the hook and the two environment variables
listed) and `claude plugin test` on the mod. The mod's own tests check the rows for `#`, the filter by id and by
name, the own topic left out, the kinds after a whole id and their filter, and no rows without a map or with
an unreadable `state.json`. The mod was also type-checked with TypeScript against the declarations of Claude
Code 2.1.333. A live check ran a real Claude Code 2.1.337 session of a test map with no model reachable: Tab
with no row highlighted takes the first row, Down then Tab or Enter takes the highlighted one, Esc closes the
list, Enter with no row highlighted sends the message, the list shows five rows and scrolls, a taken topic
offers the three kinds next (Tab twice gives `#x:all`), and the prompt hook ran before the failed model
request; it found the queued-message defect and the two minor ones listed above.

## Open items and risks

- **Not tried live:** kitty and the terminal of the map window (the check ran Claude Code in a plain tmux
  session), and reading a real conversation through a grant.
- **Older Claude Code.** Before 2.1.292 there are no mods; whether such a version still starts with a
  `--plugin-dir` whose hooks file names a module is not checked. Konvolut documents no minimum version of
  Claude Code.
- **A shared, watched folder.** All sessions of a map load the mod from one folder and write their type
  declarations into it; no problem is known, but none was looked for live.
- **Requests from the card** go through the same hook: a card's text that holds `#x:all` would give that
  message a grant for x. The texts come from the owner's own map.
- **Grants outlive the turn.** They hold until the owner's next message, so the helpers the agent started in
  that turn keep the access too.
- The declarations of 2.1.333 do not list `prompt.autocomplete` among the calls a test can make on its `$`,
  though `claude plugin test` runs it; the mod's test casts for it.
