[Konvolut](../../README.md) / [Documentation](../README.md) / Migrating an old session

# Migrating an old session

This page explains how to bring a Claude Code conversation you had before Konvolut into a map, and how to
bring it in again after it has grown.

## What it does

A long Claude Code conversation you had before Konvolut can be brought into a map: split into topics,
with cards, links and the old messages in each topic's Conversation tab and history file.

- **Claude does the reading and the sorting**, guided by the skill in `.claude/skills/konvolut-migrate/`
  (a skill is a set of instructions Claude Code loads when a request matches it).
- **Three commands do the mechanical part**:

```
konvolut [--project PATH] migrate extract SESSION [--out DIR]   turns and readable chunks of a session (file or id)
konvolut [--project PATH] migrate check DIR                     validate DIR/plan.json, show what would change
konvolut [--project PATH] migrate apply DIR [--workdir PATH] [--no-sessions] [--session-chars N]
                                                                write the plan into the map
konvolut migrate install-skill                                  copy the skill to ~/.claude/skills
```

- **Nothing is written into the map before you approve the plan.**
- **A topic without a session of its own gets one** that already holds its imported messages, so opening
  the topic resumes the old conversation (see [Seeded sessions](#seeded-sessions)).

The work folder and the archive hold the whole old conversation: keep them private.

## Running it

In a Claude Code session started inside this repository the skill is available at once; after
`konvolut migrate install-skill` it is available in any folder. Then ask, for example, "migrate my session
<id> into a new Konvolut map" or "bring this conversation into my map". The skill:

1. **Finds the session file** and asks which project the conversation belongs to, unless that is clear.
   If that project folder has no map yet, apply creates one; otherwise the conversation goes into the
   existing map. If you name a folder for the map instead, it uses that one (`--home`).
2. **Runs `extract`**: one record per owner turn (`turns.jsonl`) and chunks of about 60 000 characters
   (`chunks/`), in a work folder (by default `migrate/<session id>` in the map folder).
3. **Reads the chunks one at a time**, keeping running notes (`notes.md`). Long sessions are read by
   subagents one after another, never in parallel, to keep memory use low.
4. **Writes `plan.json`**: 5 to 20 topics (new ones with explicit ids, labels and families, or existing
   ones), their dated conclusions and debts, links, and the topic of every turn.
5. **Runs `check`**, shows you the summary and the turns it was unsure about, and **waits for your
   approval**.
6. **Runs `apply`**, which:
   - creates the new topics and appends to existing cards (never rewrites them);
   - adds the missing links;
   - adds the messages to `data/past_messages.json` (the archive of the Conversation tab);
   - writes the history files, keeping any history file it did not make. Its own part is clearly
     delimited; once you edit that part by hand, a later apply leaves the file as it is and says so;
   - seeds the sessions of topics that have none yet (see [Seeded sessions](#seeded-sessions)).

   A history file saved while apply runs is not written: apply lists it as "changed during apply"; run
   apply again.

Afterwards, open the map with `konvolut start` in the project folder. Topic sessions that were already
open learn about their imported conversation when they start again.

Conclusions and debts written by an import carry the day of the old conversation, without a time; a debt
the plan gives no date carries the day of the import (see
[The card file](files-and-configuration.md#the-card-file)).

## What is a turn

A turn is a message of yours (also one that holds only images) with the agent's final answer, the text
after its last tool call.

- Messages you typed while the agent was working are added to the turn they arrived in, marked
  `[sent while the agent was working, HH:MM]`.
- When the agent reported again later, after background work finished, that report follows under
  `[later HH:MM]`.

## Running it again

Running it again later for a session that has grown imports only what is new.

- The earlier turns must still be the same; otherwise it stops and says so.
- The answer of the last imported turn is refreshed.
- Conclusions, debts and links an earlier import added are never added again, even after you edited,
  closed or removed them.
- `data/migrations.json` in the map folder records what each import did.

## Seeded sessions

A topic that gets imported messages and has no Claude Code session of its own yet gets one that already
holds them. Opening the topic resumes it, so the terminal shows the imported conversation and Claude
remembers it.

What the seeded session holds:

- **One opening note from Konvolut**: this is the earlier conversation (named after the plan's session
  label, for example "spring talk"), tool calls are not included, and the whole conversation is in the
  topic's history file.
- **Your messages and the final answers** with their own text. Only compaction summaries keep a short mark
  that they are not your words.
- **A closing marker**: the imported part ends there, and what follows is new.

Limits and naming:

- A topic gets at most 400 000 characters of this text (`--session-chars N`). When it has more, the newest
  messages that fit go in, never cut in the middle, and the opening note says how many earlier ones are
  left out.
- The session is named after the topic, so Claude Code's own session list (`claude --resume`) shows the
  topic's name rather than the opening note.
- The written replies name no model, so a seeded topic opens on your default model.
- `--no-sessions` skips seeding.

Exceptions and later imports:

- **A topic that already has a session** keeps it untouched: its imported messages are in the card's
  Conversation tab and the history file, and the session learns where they are when it starts again.
- **A topic whose first thought still waits** (it was made with a first thought, by `konvolut new` or in
  the new-topic form, and its session has not started yet) is not seeded either: its imported messages
  are in the Conversation tab and the history file. `check` and `apply` say so.
- **A later apply** writes a seeded session again with the new messages as long as you have not continued
  it (the file is still exactly as the import wrote it). A session you have continued is left alone, and
  the new messages are in the Conversation tab and the history file only.
- **No double messages.** The Conversation tab shows the imported messages once: their copies in the
  topic's own session are not repeated as new work (the import marks the lines it writes with a field
  Claude Code ignores). Sessions seeded by older versions are recognised too (see
  [Updating](install.md#updating)).

This relies on Claude Code resuming a session file it did not write (tested with Claude Code 2.1.332; the
format is undocumented). If a later version refuses such a file, the topic's tab shows Claude Code's
error. Delete the seeded file (its path is in `data/migrations.json`), and the topic starts an empty
session, as without seeding. The Conversation tab and the history file still hold the imported
conversation either way.

## Options

- **`--project PATH`** names the project whose map gets the conversation. Without it: the map of the
  current folder, or `$KONVOLUT_HOME` inside a topic session. A new map of a project runs its topic
  sessions in that folder.
- **`--home PATH`** instead puts the map into a folder of your choice. A new map there runs its sessions in
  `--workdir PATH` of `apply`, by default in the folder the old session was started in.
- Both options may also follow the command: `konvolut migrate check DIR --home PATH`.
- **`--out DIR`** (extract): the work folder, by default `migrate/<session id>` in the map folder.
- **`SESSION`** (extract): the path of a session file, or a session id, which is looked up in Claude
  Code's projects folder.
- **`--no-sessions`** and **`--session-chars N`** (apply): see [Seeded sessions](#seeded-sessions).
- **`konvolut migrate install-skill`** copies the skill to `~/.claude/skills`, or to
  `$CLAUDE_CONFIG_DIR/skills` when that variable is set, and writes the full path of the `konvolut`
  command into it. Claude Code picks it up in new sessions started in any folder.

More on how the import was designed is in [design/migrate.md](../design/migrate.md).
