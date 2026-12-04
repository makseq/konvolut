# Migrating an old Claude Code session into a map

- **Status:** implemented. The known gaps are listed under "Open items".
- **Date:** planned 2026-11-28, landed 2026-11-29.
- **Commits on main:** `ea23731` (Add session migration, seeded sessions and single-press pan);
  `a4ae88b` (One map per project folder) changed how the commands choose a map and which project
  folder a new map gets; `41fbbc0` (the migration texts call the conversation the card's
  Conversation tab).
- **Code:** `src/konvolut/migrate.py`, `.claude/skills/konvolut-migrate/SKILL.md`; the turn rules in
  `src/konvolut/sessions.py`. User-facing description: the user guide's
  [migrate.md](../guide/migrate.md), with [Seeded sessions](../guide/migrate.md#seeded-sessions).

## Problem

A long Claude Code conversation from before Konvolut mixes many lines of work in one session.
Splitting such a conversation into topics had been done by hand, with agents doing the reading. It
worked, but it was a one-off effort each time, and nothing of it could be repeated or tested. The
goal was a feature in the repository that brings any old session into a map: either as a new map,
or into a map that already exists.

## Decisions and reasons

**1. Code does the mechanical part; a skill does the judgement.** Reading a conversation, choosing
topics, writing conclusions and debts and sorting every turn needs judgement, so it is done by
Claude, guided by a skill (`konvolut-migrate`). Everything that must be exact and repeatable
(parsing the session file, validating the plan, writing into the map) is code with tests. The two
meet in one file, `plan.json`, which Claude writes and the code checks.

**2. Three commands.**

- `konvolut migrate extract SESSION` reads the session file line by line (such files can be
  hundreds of megabytes) and writes a work folder (by default `migrate/<session id>` in the map
  folder): `turns.jsonl` with one record per owner turn, `chunks/NNN.md` with readable chunks of at
  most 60 000 characters, and `index.json` (source file, number of turns, time range, chunk list).
  It uses the same rules for "what is a turn" as the card's Conversation tab (`sessions.py`), so there is
  one parser, not two. A turn is never split across chunks; a single oversized turn is cut inside
  its chunk with a marker but stays whole in `turns.jsonl`.
- `konvolut migrate check DIR` validates `plan.json` against the turns and the target map and prints
  what would change: topics with their turn counts, the turns marked as unsure, links, items already
  present. It writes nothing.
- `konvolut migrate apply DIR` takes the map's write lock, validates the plan again under the lock
  (the map may have changed since `check`), and only then writes.

`konvolut migrate install-skill` copies the skill into Claude Code's personal skills folder
(`$CLAUDE_CONFIG_DIR/skills`, else `~/.claude/skills`), with the full path of the konvolut command
written into it, so it works in any folder; in a session started inside the repository it is found
without that.

**3. A turn is identified by its own id, not by its position.** Each turn record carries the id of
the user entry that started it and a hash of that message. A second import of a session that has
grown since checks that every earlier turn still has the same id and hash; if not (the session was
rewound, edited, or another file has the same id), it stops. Only the answer of the last imported
turn may change: it is refreshed, because an extraction taken while the agent was still answering
records a partial reply.

**4. A record of what each import did.** `data/migrations.json` lists, per source session, the
topics the import created, the conclusions, debts and links it added, the history files it owns
(with a fingerprint of what it wrote), the sessions it seeded (with a fingerprint) and the turns it
imported. Re-applying the same plan, or the plan of a grown session, adds only what is new. The card
text alone could not serve as this record: once the owner edits or closes an imported debt, its
original text is gone from the card, and a re-apply would add it again as an open debt.

**5. Cards are only appended to.** New conclusions and debts are added through the card's locked
update, with the dates and statuses from the plan (`open`, `done`, `dropped`, or `deferred` with an
`until` date). An item whose text is already in the card is not added a second time.

**6. New topics get exactly the id, label and family of the plan.** They are placed next to the
last topic of their family and get no automatic links: only the links in the plan are added. A plan
topic marked as new whose id is already on the map is refused, unless this same import created it
earlier. A card file that belongs to no topic is refused too, instead of being taken over.

**7. History files that someone else made are kept.** A history file (`history/<topic id>.md`) that
the import made, and that nobody changed since, is rewritten as a whole. In any other file the
import's text is one delimited section (`<!-- konvolut-import begin KEY -->` ... `end KEY`), appended
or replaced in place. A section that was changed by hand is left as it is, and `apply` says so.

**8. The card's Conversation tab gets the messages through its archive.** Imported messages are merged
into `data/past_messages.json` under a key derived from the source session id; messages of other
imports in that file are kept. The map server re-reads the file when it changes, so a running map
shows a new import without a restart.

**9. Seeded sessions (added during implementation).** A topic that gets imported messages and has
no Claude Code session yet gets one that already holds them, so opening the topic resumes a
conversation Claude remembers:

- one opening note (what this is, where the whole conversation is), then the owner's messages and the
  final answers, then one closing marker after which new work follows;
- at most 400 000 characters (`--session-chars N`): the newest turns that fit, a turn never cut in
  the middle; the opening note says how many earlier ones are only in the history file;
- every record the import writes carries a field Claude Code ignores (`konvolutImport`), so the
  card's Conversation tab and `konvolut read` show those turns once, as imported;
- the session is named after the topic, so Claude Code's own session list shows the topic's name;
- a later apply writes the session again only while it is still exactly as the import wrote it; a
  session the owner has continued is never touched;
- a topic that already has a session keeps it; a topic whose first thought is still waiting for its
  session is not seeded either.

This relies on Claude Code resuming a session file it did not write (tested with Claude Code
2.1.332; the format is undocumented). If a later version refuses such a file, deleting it gives the
topic an empty session, as without seeding. `--no-sessions` turns seeding off.

**10. The skill reads one chunk at a time.** It keeps running notes (`notes.md`) as its memory, and
for long sessions hands chunks to subagents strictly one after another: several readers at once
each load a large chunk and have exhausted a machine's memory before. It proposes 5 to 20 topics,
each a distinct line of work rather than a stretch of time, shows the `check` summary and the unsure
turns, and **waits for the owner's approval** before `apply`.

**11. Which map (since `a4ae88b`).** Every command names the map with `--project PROJECT` (the map of
that project folder) or, only when the owner names a folder, `--home HOME`. Both may also follow the
command. A new map found from a project folder runs its sessions in that folder. With `--home` or
`$KONVOLUT_HOME`, the default project folder of a new map is the folder Claude Code filed the old
session under, not the first working directory seen in it, which can be a subfolder the session
moved to.

## Rejected options

- **One agent pass with no code.** Not repeatable and not testable; validation would depend on the
  model's care.
- **Turn numbers as identity.** A position cannot tell an old turn from a different one when the
  start of a file changes.
- **The existing card commands for adding items.** They stamp the current time and always create an open
  debt, so the history of the old conversation would be lost.
- **The existing new-topic path.** It derives the id from the name, inherits a nearby family and adds
  automatic links, so the ids in the plan would not match what is created.
- **Rewriting every history file from the archive.** A history file can hold material that is not in
  the archive; rewriting it would delete that.
- **Reading chunks in parallel.** Faster, but it has run machines out of memory.
- **Making already open sessions pick up their imported history at once.** That would need a pointer
  in every per-message text. The smallest version tells the owner to reopen those topics; they learn
  about it when they start again.

## What review changed

The plan was reviewed before implementation; all eight findings were accepted:

- a grown session can change the last imported answer, and a changed beginning must be refused
  (decision 3);
- re-applying a plan must accept the topics this import created but still refuse unrelated
  topics with the same id, checked again under the write lock (decision 6);
- re-apply must not rely on the card text alone (decision 4);
- existing history files are independent and must be preserved (decision 7);
- the card actions lose historical dates and statuses (decision 5);
- topic creation must use the plan's explicit ids, labels and families (decision 6);
- a message that holds only images is a turn of its own, otherwise its answer is attributed to the
  previous message;
- open sessions do not learn about a new import; the smallest fix is the reopen note.

The implementation review found seven defects; five were fixed:

- a hand correction inside the import's section of a history file was overwritten; now the section
  is replaced only while it is as the import wrote it;
- an editor save between apply's read and its write was lost; the file signature from the read is
  now checked at the write, and a changed file is listed as "changed during apply";
- Claude Code could create a topic's session in the instant before a seed replaced it; a first seed
  is now created only if no file of that name exists, in one step;
- an apply cut short left cards and sessions without their record; the record is now saved after
  every step that writes, and the topics are recorded before they are created;
- a session id with `../` on the map could make apply write outside the session folder; such ids are
  refused before anything is written.

## Open items

- **The report can say a history file was rewritten when apply skipped it.** Apply makes its summary
  first and writes the history files after it. A hand correction of the import's part of a file made
  in between is kept and the file is skipped, but the summary is not updated, so it still says
  "rewritten (made by this import)" and the file is not listed under "Not written" (a finding of the
  final review, not fixed).
- **Earlier answers are not compared.** A later import checks each earlier turn by the id and text of
  the message that started it; a changed earlier answer or a changed message queued during an earlier
  turn is not detected (a minor review finding that was not changed).
- **A seeded session whose turns all moved away stays.** When a later plan moves every imported turn of
  a topic to other topics, the topic's history file is updated, but its seeded session is left as it
  was, because sessions are planned only for topics that have imported messages now.
- **Re-seeding has a tiny window.** A session written again replaces the file after comparing its
  signature; a save in the instant between the two is not seen (noted in the code).
- **Format dependence.** Extraction and seeding follow Claude Code's undocumented session format; a
  change there has to be followed in `sessions.py`.
