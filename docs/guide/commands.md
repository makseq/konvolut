[Konvolut](../../README.md) / [Documentation](../README.md) / Commands

# Commands

This page lists the `konvolut` commands that you and the topic sessions type: the map commands, the card
commands, `konvolut read` (a topic's conversation, or its card), and how topic ids work. `konvolut` alone, or with an unknown word, prints a
short usage text. The commands that bring an old session in are on [Migrating an old session](migrate.md).

## Map commands

```
konvolut install                                  the konvolut command in any folder
konvolut [--home PATH | --project PATH] COMMAND   the map of a folder you choose
konvolut init [--workdir PATH]                    create the map of this folder or of PATH (start does it too)
konvolut start | stop | status                    server, terminal and the map window; status names the map folder
konvolut move left|right|up|down                  go to the neighbouring topic
konvolut focus TOPIC_ID                           make a topic current
konvolut new-form                                 open the new-topic form on the map
konvolut focus-map                                give the keyboard to the map (terminal in the map window)
konvolut print-command TOPIC_ID                   the claude command a topic tab runs
```

- `install` is described in [Install](install.md#install), and `start`, `stop` and `status` in
  [Start and stop](install.md#start-and-stop).
- `--home` and `--project` choose the map; without them, a command uses the map of the current folder (see
  [Where a map lives](install.md#where-a-map-lives)).
- `move`, `focus`, `new-form` and `focus-map` talk to the running map server. The terminal's own keys call
  `move`, `new-form` and `focus-map` (see [How the terminal behaves](terminal.md#how-the-terminal-behaves)).

## Card commands for topic sessions

A topic session calls these commands itself; the topic comes from `$TOPIC_ID`, which every tab sets. They
change the card files directly, so they work with or without the map server, and each answers with one
line.

```
konvolut conclude "text" [--replaces N,M]      record a conclusion (it replaces conclusions N and M)
konvolut debt "text"                           add a debt
konvolut done N | drop N | reopen N            debt N is done | dropped | open again
konvolut defer N YYYY-MM-DD                    defer debt N until that date
konvolut keep N --why "..."                    a check found debt N still needed
konvolut archive N --why "..." | restore N     conclusion N no longer holds | holds again
konvolut confirm N --why "..."                 a check found conclusion N still holds
konvolut inbox N debt [--text "..."]           note N becomes an open debt (worded by --text)
konvolut inbox N noted --why "..."             note N is taken into account (or: obsolete --why "...")
konvolut note TOPIC_ID "text"                  send a note to another topic
konvolut new "name" ["first thought"] [--mode all|conclusions|sometimes|none]
```

- **N** is the number in square brackets in the card (`3` or `[3]`); conclusions, debts and notes each
  have their own numbers. A debt can only be deferred to a date after today.
- **`--why "one line"`** says why: `done`, `drop`, `defer` and `reopen` take it (for done: the evidence,
  such as a commit, a file or a command's result), and `keep`, `confirm`, `archive` and the fates noted
  and obsolete always need it.
- **`--by check`** (on done, drop and archive) and **`--by build`** (on done) say that the change answers
  one of the card's requests (see [Working the card](using-the-map.md#working-the-card)); such a change
  needs `--why`. Without `--by` a change is written as the session's own; your own changes come from the
  page.
- **`--replaces`**: the conclusions it names (`4,7`, `4, 7` or `[4] [7]`) are archived as "replaced by"
  the new one in the same write, and nothing is written when one of them is not a conclusion of the topic
  that holds.
- **Options are words of their own** (`--why "..."` or `--why=...`), so a quoted text that merely contains
  `--why` stays text; a word a command does not take is refused rather than lost.
- **`konvolut new`** creates a topic next to the session's own topic, in the same family. The session is
  asked to do this only with your consent. Your screen does not switch to the new topic; its session
  starts when you open it.
- **The first thought** becomes the new topic's description and the first message of its session, sent
  by itself when the session starts. A thought of a single word, or one that starts with `-`, `/` or `!`,
  is sent after a line "First thought on this topic:", so that Claude Code does not read it as an option
  or a command.
- **`--mode`** says how the new topic sees the session's topic: `all` (sees everything), `conclusions`
  (sees only conclusions; the default), `sometimes` (occasionally looks into the data) or `none` (no
  link). `full` and `occasional` are accepted for `all` and `sometimes`. See
  [Links between topics](using-the-map.md#links-between-topics).

In your own shell, the card commands need the topic as `TOPIC_ID`, in the project folder or with
`--project`, for example `TOPIC_ID=garden konvolut reopen 3`. Such a change is written as a session's,
not as yours: the buttons on the card are what writes your own changes.

## Reading a topic's conversation

A session can also read, on demand, the original Claude Code conversation of its own topic (also what
was said before a compaction) and of the topics it sees everything in, with the helpers (subagents) that
conversation started:

```
konvolut read [TOPIC_ID] [--turns A[-B]] [--grep TEXT] [--since YYYY-MM-DD] [--page N]
konvolut read [TOPIC_ID] --agents [--grep TEXT] [--page N]
konvolut read [TOPIC_ID] --agent AGENT_ID [--grep TEXT] [--page N]
```

- **The topic** defaults to `$TOPIC_ID`.
- **Without options** it shows the turns of the conversation: your messages (also those typed while the
  agent was working) and the agent's final answers, numbered from the start of the file. An automatic
  summary after a compaction is replaced by one marker line.
- **`--turns`, `--since` and `--grep`** (any case) choose turns.
- **`--agents`** lists the helpers with their time, kind, description, number of tool calls and the start
  of their report.
- **`--agent ID`** (the id or its first 4 or more characters) shows one helper's task, its texts, one line
  per tool call, and its report.
- **Pages.** The text comes in pages of at most 24 000 bytes, so it fits what Claude Code shows of a
  command's output. Page 1 is the oldest; without `--page` the last (newest) page is shown, and each page
  names the exact commands for the previous and the next one.
- **Who may read what.** A session reads only its own topic and the topics it sees everything in; in your
  own shell (no `$TOPIC_ID`) every topic can be read. Your latest message to a session widens this until
  your next one (one sent while the agent still works keeps it): a topic it refers to with `#id:all` can be
  read too (see
  [Referring to a topic in a message](using-the-map.md#referring-to-a-topic-in-a-message)).

The start text of each session lists the exact `read` commands for its topic and for the topics it sees
everything in. More on how the reader came to be in [design/session-reader.md](../design/session-reader.md).

## Reading a topic's card

```
konvolut read [TOPIC_ID] --card [--page N]
```

It shows what holds now on a topic's card, as the asking session may see it. The card file itself also keeps
archived conclusions, closed debts and decided notes, and it shows everything whatever the link, so sessions
are pointed to this command instead.

- **Its own topic** (the default): every conclusion that holds and every open debt, numbered and whole, the
  undecided notes, one line counting what is archived, closed or deferred, or decided (those are in the card
  file, whose path it names), and then what the topic sees in other topics, as the session's start text
  shows it, each topic followed by the command that shows all that holds there.
- **A topic it has a link to**, as that link shows it: under "sees everything" its conclusions that hold
  (without numbers, as other topics' conclusions are always shown), its open debts and how to read its
  conversation; under "only conclusions" its conclusions, with a line saying that its debts are not shown;
  under "occasionally looks in" what it is about and where its card is.
- **Who may ask.** A session asks for its own topic and for any topic it has a link to, in any mode; in your
  own shell (no `$TOPIC_ID`) every topic is shown as under "sees everything". A topic your latest message
  to the session refers to (`#id`, `#id:all`, `#id:conclusions`, `#id:sometimes`) can be asked for until
  your next message, even without a link: it is shown as a link of the reference's kind would show it, or as
  the session's own link does when that shows more.
- **Pages** as for a conversation, but the first page is the default.
- **The session is told later.** The other topics' conclusions and debts a session was shown this way count
  as received: they are not sent again as new before your next message, and the session is told when one of
  them stops holding. Only what the session's link itself shows counts: the debts shown under an `#id:all`
  reference to a topic it sees only conclusions in do not, and nothing shown of a topic it has no link to
  does. Your shell's views count for no session.

The texts a session gets before your messages point to this command when a list is longer than they show.

## Topic ids

Every topic has an id, a short form of the name it was made with (renaming a topic keeps its id): `first`
for the topic a fresh map starts with, `garden_beds` for a topic called "Garden beds". The commands `focus`, `note`, `read` and `print-command` take it.

How an id is made from the name:

- lower-case Latin letters and digits, with `_` between words: letters with accents lose them, letters of
  other alphabets are left out, and any run of other characters becomes one `_`;
- at most about 24 characters, cut at a word boundary where possible;
- `topic` in front when the name gives no Latin letters or digits, or starts with a digit;
- `_2`, `_3` and so on when the id is taken already.

Where to see an id:

- `konvolut status` names the current topic with its id;
- the card file is `cards/<id>.md` in the map folder;
- the answer of `konvolut new` names the id of the topic it created;
- a session's start text lists every topic on the map with its id.

A topic made by an import gets the id its plan gives (see [Migrating an old session](migrate.md)).
