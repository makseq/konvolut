# The time of each message

- **Status:** implemented, tested, and tried in a live Claude Code session (2.1.337).
- **Date:** 2026-12-06.
- **Commits:** the one that added this record (branch `message-times`).
- **Code:** `src/konvolut/claude_mod/hooks/times.ts` (registered by `hooks/register.ts`; tests in
  `hooks/times.test.ts`), `src/konvolut/claude.py` (`MOD_FILES`: the file is copied into the map's run folder
  with the rest of the mod). Tests: `tests/test_claude_mod.py` (the copy, `claude plugin validate`, `claude
  plugin test`). User-facing description: [The time of each message](../guide/terminal.md#the-time-of-each-message).

## Problem

The owner wanted every message in a topic session's terminal to carry its date and time, as
`2026-10-12 23:10:20`, preferably in green.

## Decisions and reasons

**1. Claude Code's own setting was not used.** Claude Code 2.1.337 has two settings that are in no menu:
`showMessageTimestamps` ("Stamp each message with its arrival time") and `timeFormat` (a strftime pattern
such as `%Y-%m-%d %H:%M:%S`). Tried in a session with no model reachable, given through `--settings` (as
Konvolut gives its hooks) and through a project's settings file: the format applies, but the stamps showed
only in the detailed view (Ctrl+O), next to the agent's replies; Claude Code's code stamps the person's own
messages only in that view; and a stamp is always drawn dim, in no colour a setting chooses. So the setting
cannot give what was asked, and `timeFormat` would also change every other time Claude Code shows.

**2. A line drawn by Konvolut's mod.** The mod that already lists the topics under `#` (see
[topic-references.md](topic-references.md)) hooks the drawing of two kinds of rows (`ui.render`): every
user-role row (`UserMessage`: the owner's message, a background task's notification, a message from another
agent) and the block that opens an agent's reply (`AssistantMessage` with `isFirstOfReply`; the rest of a
reply gets no line of its own). Around what Claude Code draws, it puts one green line, `> ` and the date and
time, on the terminal only (other surfaces, such as the desktop or phone apps of a remote session, draw rows
their own way). The colour is the plain name `green`, which Claude Code turns into a soft green that reads on
light and dark themes.

**2a. Where the line goes.** Claude Code starts a message row with a blank line. A first version put the time
above the whole row, so it stood right under the row before and a blank line apart from its own message (the
owner saw it stick to the previous message). Now the time is painted on that blank line, as a box placed over
it (`position: "absolute"`), and the mod adds a blank line of its own above, so the time sits right on its
message. It is painted after the row: in the detailed view (ctrl+o) Claude Code draws its own short time and
model at the right end of a line, with the spaces before them, which covered a time painted first. The row's
shape differs by kind and view, as seen in Claude Code 2.1.337: the owner's message has the blank line in both
views; the opening block of a reply has it in the normal view only, while in the detailed view it starts with
its text under Claude Code's own time line, so there the time goes on a line of its own just above it. A
render of a reply does not say which view it is in; the owner's message rows do (`isExpanded`), and rows are
drawn from the top, so the mod keeps the last answer of a row drawn on the terminal (another surface, such as a
remote app, has views of its own). Rows whose shape was not looked at (a background task's
notification, a message from another agent) get a blank line, the time, then the row, which can cover
nothing. The `>` sets the line apart from the text of the messages.

**3. The time comes from the session file.** A row is drawn with its id, which is the `uuid` of its line in the
session's transcript, and that line has the row's `timestamp`; the transcript's path comes from
`$.session.info()`. The mod reads the file once from the start, in ranges of at most 4 000 000 bytes (a mod
reads 4 MiB at most at a time), keeps each id with its time, and later reads only what was added; a shorter
file in its place is read again from the start. A resumed session therefore shows the times the messages
were written. Only two fields of a line are read, so the mod depends on little of the file's undocumented
format; the knowledge of the rest stays in `sessions.py`.

**4. A row the file does not hold yet shows the moment it is drawn.** In the live check, a new message and
its reply were drawn before Claude Code wrote them to the file, and the drawing of a finished row is not
asked again, so a row waiting for the file would never get its line. Such a row is a new one, so the time it
is drawn is its arrival time (within the second, as the live check showed against the file's times). After a
restart the same rows show the file's times. When the session keeps no transcript or reading it fails, no
line is drawn rather than the clock's time, which would make an old row look new; the next row tries the
reading again. When the clock fails, the row is drawn as Claude Code draws it, without a line. A row's id and
time never change, so a time once read is not checked against the file again.

**4a. A row keeps the time it was first shown with, and a forked session is read in its new file.** On
2026-12-09 the owner saw times jump in a session of a live map: replies written after midnight showed 07:05,
the moment the owner came back and the rows were drawn again. That session had moved, while running, to a new
transcript file under a new session id (a fork, which the file records as inherited after a login to the
account); the rows that followed were not found in the file the mod read, so every drawing gave them the time of
that drawing. The mod now keeps the clock's time a row the file does not hold was first shown with and gives it
again when the row is drawn again (a resize, a scroll in the fullscreen layout, another view), until the file
holds the row, whose own time then wins; two drawings of a row at once share one time. It reads the file named
by the session's
current id (`$.session.id()`) when that file is there, before the one `transcriptPath` names. After `/branch`,
tried live, both name the new file; after the owner's fork, which could not be repeated here, the rows not being
found point to `transcriptPath` still naming the old file. The kept times live in the mod's memory, so a reload
of the mod (when its files change) starts them over.

**5. Local time, fixed format.** The text is built from the date's local fields, so it follows the computer's
time zone and needs no setting.

## How it was checked

The mod's tests (`claude plugin test`) cover the format, the rows of a transcript text (lines that are not
JSON, rows without an id or a valid time, an unfinished last line), the green line above a message and above
the opening block of a reply and none above the rest of a reply, where the line goes (on the blank first line
of a message and of a reply in the normal view, painted after the row with a blank line above; just above a
reply in the detailed view and back after it; apart from a background task's notification), a row not yet in
the file (the time of the
mocked clock) and one added to the file later, a file larger than one read with a row across the edge of
two ranges, a file replaced by a shorter one, no line (with a working clock) when the file cannot be read or
the session keeps none, a failed reading tried again by the next row, no line when the clock fails, and none
on another surface; each was checked to fail without the code it protects. `tests/test_claude_mod.py`
checks that the new file is copied with the mod and that validate lists the render hooks.

A live check ran a real Claude Code 2.1.337 in a scratch folder with the mod given by `--plugin-dir`, against
a stand-in for the model API on 127.0.0.1 that answers every message with a fixed reply: an invented
resumed conversation showed `2026-10-12 23:10:20` and `2026-10-12 23:10:31` (its October times in local
summer time) above the message and the reply; a new message and its reply showed the time they arrived;
after a restart they showed the file's times; the colour was a green. The stand-in also answered with a tool
call (a harmless `echo` in the scratch folder): the text before the call and the text after it each got their
own line, the tool's row none. In the normal view each line stood on its message with a blank line above, also
after a restart; in the detailed view the line of a reply stood just under Claude Code's own time line, above
the reply's text. The owner saw the first version in a topic session of the live map. A resumed invented
transcript of 72 MB opened as fast with the mod as without it (about half a second until the last reply
showed), and the times filled in within three seconds.

A further live check forked a session with `/branch` and drew it again by resizing the terminal: the rows kept
their times, and the resumed rows showed the times from the new file. Its tests: a row not in the file keeps
its first time when drawn again seven hours later and shows its own once the file holds it, two drawings of a
row at once show one time, a session whose id names another file than `transcriptPath` is read in that file,
and an id with no file of its own leaves the file `transcriptPath` names.

The code review (Codex) of the placement found that a message drawn on another surface could change the view the
mod keeps for the terminal, and that the tests did not check where on the row the line is painted; both fixed.
The code review (Codex) found that a transcript that could not be read gave every row the clock's time;
fixed as decision 4 says. Its other finding, a file replaced by a shorter one that keeps a row's id with
another time, was not taken: Claude Code gives every row a new id and never changes a row's time.

## Open items and risks

- **Not tried live:** notifications of background tasks and messages from other agents (their rows' ids are
  expected in the main transcript; a row whose id is not there shows the time it is drawn), and the second
  version's placement in kitty and in the terminal of the map window (the check ran Claude Code in a plain
  tmux session).
- **Placement follows what Claude Code 2.1.337 draws.** If a later version stops starting message rows with a
  blank line, the time would cover a message's first line; the tests cannot see that, only a look can.
- **A very long transcript** is read whole once when a session opens; 72 MB took under three seconds in the
  check, during which the rows show without times.
- **Early access.** Mods are marked as early access in Claude Code; if an update changes the render hooks or
  the row ids, the lines disappear or show the time of drawing, and nothing else is affected.
