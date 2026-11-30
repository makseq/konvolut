---
name: konvolut-migrate
description: Migrate (import, bring, move) an old Claude Code session or conversation into a Konvolut topic map - split a long conversation into topics with cards, links and a searchable archive, either as a new map or into an existing one. Use when the owner asks to "migrate this session into Konvolut", "import an old conversation into the map", "split this long session into Konvolut topics", or to re-import a session that has grown since an earlier import.
---

# Migrating an old Claude Code session into a Konvolut map

Command path: bin/konvolut in the Konvolut repository (konvolut migrate install-skill writes the full path here).
Below, `konvolut` means that command. Every command names the map with `--project PROJECT`, the project
folder whose map gets the conversation (konvolut keeps the map of each project folder in a folder of its
own and finds it from that path), or with `--home HOME` only when the owner names a folder for the map.
Always pass one of them: a topic session has `$KONVOLUT_HOME` set to its own map.

The work has a mechanical part (the `konvolut migrate` commands: extract, check, apply) and a part
that needs judgement, yours: reading the conversation, choosing topics, writing conclusions and
debts, sorting every turn. Nothing is written into the map before the owner has approved the plan.

**Privacy.** The work folder and the imported archive hold the whole conversation. It is the owner's
private data: never copy it into a repository, an issue, a message or any outside service.

## 1. Find the session

- Claude Code keeps sessions in `~/.claude/projects/<project folder>/<session id>.jsonl`; the project
  folder is the working directory with every character other than a Latin letter or digit replaced
  by `-` (for `/work/garden` it is `-work-garden`).
- "This session" is usually the most recently changed file there: `ls -t ~/.claude/projects/<folder>/*.jsonl | head -3`.
  Confirm with the owner when there is any doubt (size, date, first message).
- A session id alone is enough for extract; it is looked up in all project folders.

## 2. Which map: the project folder

Ask the owner which project the conversation belongs to, unless it is clear. PROJECT is that project's
folder, where its topic sessions run: usually the folder the old session was started in (its folder
under `~/.claude/projects` is that path with `-`). `konvolut --project PROJECT status` prints the map
folder (HOME below) and either its project folder or that there is no map in it yet.
- **New map** (no map there yet): apply creates it in HOME; its topic sessions run in PROJECT.
- **Existing map**: read `HOME/state.json` (topics: id, label, name, family; links) and the cards in
  `HOME/cards/` first. A line of work that matches an existing topic goes there (`"existing": true`)
  instead of becoming a new topic.
- **A folder the owner names** for the map: `--home HOME` instead of `--project PROJECT` in every
  command; a new map there runs its sessions in the folder the old session was started in, or in
  `--workdir PATH` given to apply.

## 3. Extract

```
konvolut --project PROJECT migrate extract SESSION          # prints the work folder DIR
```

DIR (default `HOME/migrate/<session id>`) gets `index.json` (turn count, time range, chunk list),
`turns.jsonl` (one record per owner turn) and `chunks/001.md`, `002.md`, ... (readable, about 60 000
characters each; a turn is never split; a huge turn is cut in its chunk with a marker). Each turn
heading in a chunk reads `## Turn N · date time · id XXXXXXXX`: N and the 8-character id are what the
plan uses. A turn is one owner message with the agent's final answer; messages typed while the agent
was working are inside it, marked `[sent while the agent was working, HH:MM]`; a later report after
background work follows the answer under `[later HH:MM]`.

## 4. Read the chunks, one at a time, with running notes

- Read ONE chunk, then append to `DIR/notes.md` before reading the next: the lines of work seen so far
  (with turn numbers), candidate topics, decisions and findings with their dates, open items and when
  they were closed, which turns belong where, and doubts. Never keep the whole conversation in mind:
  the notes are the memory.
- For a long session (more than about 8 chunks) give the reading to subagents, **strictly one after
  another, never in parallel**: each subagent gets one chunk and the current notes.md and appends its
  findings. Several readers at once each load a large chunk and have exhausted the machine's memory
  before; one at a time keeps it safe.
- Turns marked as an automatic summary are Claude Code's own recap after a compaction, not the
  owner's words: assign them to the topic they mostly recap.

## 5. Choose topics

- 5 to 20 topics, each a **distinct line of work** (a problem, a component, a decision area), not a
  chronology ("day 1", "morning session") and not one topic per message.
- `id`: short, lowercase Latin letters, digits and `_`, starting with a letter (for example `soil`,
  `kitchen_layout`). `label`: the short name under the point (up to about 26 characters). `name`: the
  full name. `family`: groups related topics (ids in `families` with a label); new topics are placed
  next to topics of their family.
- In an existing map reuse its topics and families where they fit; a new id must not be taken.

## 6. Cards: conclusions and debts

- **Conclusions**: decisions made and findings established, one line each, dated with the day of the
  turn where they were reached: `{"date": "2026-03-01", "text": "Beds go to the south side."}`.
- **Debts**: things left open. `status` is `open`, `done`, `dropped` or `deferred` (deferred needs
  `until`: `YYYY-MM-DD`); `date` is the day of the last status change. Record an item closed later in
  the conversation as done or dropped, not as open.
- Write them in the owner's language, short and to the point. `about` (new topics): one or two
  sentences on what the topic is about.

## 7. Links

A link from A to B says how much A's session sees of B:
- `conclusions_only` (sees only conclusions): the default for topics that depend on each other.
- `occasional_reference` (occasionally looks into the data): a loose relation.
- `full_history` (sees everything, including debts and the transcript): rare; only when A really
  works on top of B's details.
Do not link every pair: only links the owner would miss.

## 8. Assign every turn

Every turn exactly once: `{"n": 12, "uuid": "1f2e3d4c", "topic": "soil", "second": "garden", "gist": "...", "unsure": false}`.
`uuid` is the id from the turn heading (8 characters or the full one from turns.jsonl); `second` is
optional (a second topic the turn also concerns); `gist` is one line, at most 140 characters, in the
owner's language (default: the first line of the message); set `"unsure": true` whenever the topic is
a guess.

## 9. Write DIR/plan.json

```
{"session_label": "spring talk",
 "families": {"outdoor": "Outdoor"},
 "topics": [
  {"id": "soil", "existing": false, "label": "Soil", "name": "Soil experiments", "family": "outdoor",
   "about": "Beds, soil and what grows where.",
   "conclusions": [{"date": "2026-03-01", "text": "..."}],
   "debts": [{"text": "...", "status": "open", "date": "2026-03-01"},
             {"text": "...", "status": "deferred", "date": "2026-03-02", "until": "2026-04-01"}]},
  {"id": "garden", "existing": true, "conclusions": [], "debts": []}],
 "links": [{"from": "soil", "to": "garden", "mode": "conclusions_only"}],
 "assignments": [{"n": 1, "uuid": "1f2e3d4c", "topic": "soil", "gist": "...", "unsure": false}]}
```

`session_label` names the old conversation in the card's Conversation tab ("spring talk #12"). For a new
map, `default` (optional) is the topic shown first.

## 10. Check, show the owner, wait

```
konvolut --project PROJECT migrate check DIR
```

It validates everything (every turn assigned once, ids, existing topics, clashes, links, dates and
statuses) and prints what would be created and appended, including which topic sessions would be
seeded (section 11). Fix the plan until it passes. Then SHOW the
owner the summary and the list of unsure assignments, and **wait for approval**. Change the plan as
asked and check again. Do not apply without a clear yes.

## 11. Apply

```
konvolut --project PROJECT migrate apply DIR [--no-sessions] [--session-chars N]
```

It creates the new topics with exactly the planned ids, labels and families, writes their cards,
appends conclusions and debts to existing cards (keeping their dates and statuses; nothing already
there is duplicated), adds the missing links, adds the messages to the archive of the card's
Conversation tab (`data/past_messages.json`) and writes `history/<topic id>.md` transcripts (an
existing transcript not made by an import is kept; the import adds its own delimited part, and leaves a
transcript alone once the owner has edited that part by hand). It records what it did in
`data/migrations.json`. If its output lists files under "Not written" (changed during apply), run apply
again.

It also **seeds topic sessions**: a topic that got imported messages and has no Claude Code session of
its own yet gets a session file holding them, named after the topic: one opening note from Konvolut
(the earlier conversation, tool calls not included, where the history file is), the owner's messages and
the final answers with their own text (only compaction summaries are flagged), and a closing marker
after which the new work follows. Opening the topic resumes it and Claude remembers the conversation.
At most 400 000 characters per topic (`--session-chars N`): the newest messages that fit; the opening
note then says how many earlier ones are left out. The replies name no model: the topic opens on the
owner's default model. A topic that already has a session is never touched. On a later apply, a seeded
session the owner has not continued is written again with the new messages (the closing marker moves
after them); a continued one is left alone (the new messages are then in the Conversation tab and the
history file only). `--no-sessions` skips seeding. Caveat for the owner: this relies on
Claude Code's undocumented session file format (tested with 2.1.332); the history file and the
Conversation tab remain as the fallback.

Then tell the owner, using the "Topic sessions" part of apply's output:
- how to open the map: `cd PROJECT && konvolut start` (with `--home`: `konvolut --home HOME start` in the
  project folder);
- which topics were seeded: opening them resumes the imported conversation (a tab of such a topic that
  is open now must be closed and the topic opened again);
- topics that already had a session ("already has a session") learn about their imported conversation
  only when they start again: close those tabs and open the topics again.

## 12. Later: the session has grown

Run extract again into the same DIR (notes.md and plan.json stay), read only the chunks with turns
after the last imported one, add their assignments (and new conclusions, debts, links) to plan.json,
then check, show, wait, apply. Keep the items already in plan.json word for word: an imported item is
recognised by its text, so a reworded one would be added again. The earlier turns must still be the same (a rewound or edited session
stops the import with a message); the answer of the last imported turn is refreshed if it grew;
conclusions, debts and links an earlier import added are never added again, even if the owner has
edited, closed or removed them since.
