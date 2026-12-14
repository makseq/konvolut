[Konvolut](../../README.md) / [Documentation](../README.md) / Using the map

# Using the map

This page explains the Konvolut window and everyday work in it: topics, cards, links, referring to a topic
in a message, moving around the map, searching the conversations, the marks on the dots and when sessions
start.

## The window

A long working conversation with Claude Code drifts between many ideas. Konvolut gives each line of work
its own topic: every topic gets its own Claude Code session and its own card, and all topics sit as dots
on a map. The name is borrowed from Walter Benjamin's Arcades Project, where notes and excerpts are sorted by theme into
bundles, each of them a *Konvolut*.

![The Konvolut window: on the left, the terminal with the session of the topic Docs and the tabs of three open sessions above it; on the right, the header, the map of ten topics with the links of Docs, and the card of Docs open on its Debts tab](../images/konvolut-light.png)

What the window shows:

- **On the left, the terminal** of the current topic, running its own session. Every topic keeps its
  session; switching topics switches the terminal.
- **On the right, the header, the map and the card**: the dots of the topics on top, the card of the
  current topic below.
- Both sit in **one browser window**. The terminal is served by ttyd (a program that shows a terminal in a
  web page) from tmux (which keeps the sessions running). A dedicated kitty window with one tab per topic
  is the alternative (see [Choosing the terminal](terminal.md#choosing-the-terminal)).

The header holds, from left to right:

- **Konvolut's logo and the project's name**: the name of the folder the topic sessions run in (the
  `workdir` of the map's config), so two map windows of two projects are told apart at a glance.
  "Konvolut" stands there when the sessions run in the home folder.
- **Hide** (key M, only with the terminal in the window): gives the terminal the whole window (see
  [The map window with the terminal](terminal.md#the-map-window-with-the-terminal)).
- **New topic** (key N): opens the new-topic form (see [Topics](#topics)).
- **The colour scheme switch** (Auto, Light, Dark). The page is light or dark as the system is set; the
  switch fixes one of them, and the browser remembers the choice. The terminal keeps its own colours in
  both.
- **The gear** (only with the terminal in the window): the settings, where the terminal's colour theme,
  background, font, size and line height are chosen (see [Settings](terminal.md#settings)).
- **The status line**: "sessions: N", the number of topic sessions open in the terminal; "terminal not
  running" when the map server cannot reach the terminal; "map server not responding" when the page gets
  no answer from the map server.

A **message bar** appears under the header when there is something to tell, for example a session that
failed to start, or "Topic X has no open session. Click its dot to start it."

The **bar between the map and the card** is dragged up or down to share the height between them; the
browser remembers it. **"Hide map"** at the end of the card's tabs gives the card the map's height, and
"Show map" brings the map back.

## Your first session

1. In your project folder, run `konvolut start` (see [Install](install.md#install)). The first start
   creates the map of that folder with one topic, called "First topic".
2. The window opens. On the right is the map with that one dot and, below it, the topic's card, still
   empty. On the left, Claude Code starts by itself: a new session of the topic.
3. Talk to Claude as usual. Its start-up text asks it to record conclusions and debts on the card on its
   own, as soon as a decision is made or something is left open, and it may do so without asking you
   (see [What Konvolut adds to each Claude Code session](install.md#what-konvolut-adds-to-each-claude-code-session)).
4. When you start talking about another idea, Claude says so and offers a new topic for it. Agree, and it
   creates the topic next to the current one; your screen stays where it is. You can also create a topic
   yourself with **New topic** or the N key.
5. Click a dot, or use the arrow keys, to switch topics. Each topic has its own session, and the terminal
   switches with it.
6. When you are done, run `konvolut stop`. Next time, `konvolut start` opens the map again, and each
   session continues where it was when you open its topic.

To bring a conversation you had before Konvolut into the map, see [Migrating an old session](migrate.md).

## Topics

A topic is one line of work: it has its own Claude Code session, its own card and its own dot on the map.

Topics come to exist in three ways:

- **You create one**: the **New topic** button in the header, the N key on the map, Ctrl+Alt+N in the
  terminal, or the command `konvolut new-form`. All of them open the same form.
- **Claude creates one** with `konvolut new` when you agree to its offer (see
  [Card commands for topic sessions](commands.md#card-commands-for-topic-sessions)).
- **An import** of an old conversation creates several at once (see [Migrating an old session](migrate.md)).

The **new-topic form** asks for:

- **Name**: the topic's full name, at most 200 characters. The dot shows a short form of it.
- **First thought** (several lines, or nothing): it becomes the new session's first message, sent by
  itself, and the card's description.
- **How the new topic sees the current topic**: sees everything, sees only conclusions (chosen at first),
  occasionally looks into the data, or not at all (see [Links between topics](#links-between-topics)).

"Create" (or Ctrl+Enter) makes the topic; "Cancel" (or Esc) closes the form, and what you typed is still
there when it opens again. The new topic appears next to the current one, in the same family and with
the family's colour, and becomes current; its session starts by itself. A topic Claude creates with
`konvolut new` also appears next to its own topic, but your screen does not switch to it: its session
starts when you open it.

**Families** group related topics. Topics of one family share a colour, and the head of the card shows
the family's name next to the topic's name.

- A new topic joins the family of the topic it is created next to.
- A map made by `konvolut start` or `konvolut init` has one family, "General". A map made by an import
  has the families of its plan, and an import into an existing map can add families of its own.
- Families take the first five colours of the page's palette. In the card's Settings tab a topic can
  instead get a colour of its own, one of eight; "As the family" goes back to the family's colour.

Each topic also has an **id**, a short form of the name it was made with, used by the commands (see
[Topic ids](commands.md#topic-ids)).

**To rename a topic**, click its name at the top of its card: the name becomes a field. Enter saves the
new name, Esc leaves it as it was, and a click elsewhere saves it too. The full name changes everywhere, and
so does the title line of the card file; the topic keeps its id (the commands still take the old one). The short name on the map follows when it was the old name's
shortening, as for a topic made on the map; a short name chosen apart from the name (an imported topic's)
stays.

**To delete a topic**, open its card's Settings tab and press "Delete topic..." in the danger zone at the
bottom. The dialog asks whether the topic's Claude Code session goes too:

- The topic leaves the map with its links, and its session in the terminal ends. If it was the current
  topic, a neighbour on the map becomes current.
- Its card file and its imported conversation are not lost: they move to the folder `deleted/<id>/` of the
  map, with `topic.json`, the topic and its links as the map had them. A topic made on the map never gets a
  deleted topic's id; importing a conversation again (`konvolut migrate`) can bring a topic back under its id.
- With "Delete its Claude Code session too?" ticked, the files of the topic's own conversation go for good,
  so `claude --resume` no longer finds it. Left unticked, the conversation stays in Claude Code. A
  conversation the topic went on in under another id is kept either way, and the message names it: after
  `/clear` or `/resume` it may be another topic's, and after `/bg` it still runs outside the terminal.
- The last topic of a map cannot be deleted. With kitty as the terminal, close the topic's tab first.

**What cannot be done yet:** a topic cannot be moved to another family: neither the page nor a command
does it. A topic's description is the About section of its card file, which you can edit by hand (see
[The card file](files-and-configuration.md#the-card-file)).

## The card

Every topic has a card. It holds:

- the topic's **conclusions**: what was decided or learned;
- its **debts**: what is left open, each with a number;
- an **inbox** of notes from other topics.

Sessions write to their card with short commands; you can work on the card in the page, or edit the card
file by hand (see [The card file](files-and-configuration.md#the-card-file)). Every item says who changed
it last, when and why. With the terminal in the map window, buttons on the card also ask the topic's own
session to check or implement a debt, to check the conclusions and to sort out the inbox (see
[Working the card](#working-the-card)).

The card has four tabs; the browser remembers the one you chose:

- **Debts**: the inbox on the left, the debts on the right. The tab shows the number of open debts and of
  undecided notes (notes whose fate is not decided yet).
- **Conclusions**, with the number of those that hold (archived ones are not counted).
- **Conversation**: the topic's messages, imported earlier messages first, then its own session's (Ctrl+F
  searches them, see [Search](#search)). It
  reads as a conversation, oldest first.
- **Settings**: the topic's links in both directions, its colour, its description and the danger zone, which
  deletes the topic.

The lists of notes, debts and conclusions show the newest item first. File paths and text written in
backticks in an item are shown as code.

What you can do on the card yourself, with either terminal:

- **Add a debt** or **add a conclusion**: the field above the list, then "Add".
- **On an open debt**: "done", "drop", or "defer until..." a date after today. Deferred debts, and done and
  dropped ones, are folded into groups below the open ones; each has "reopen".
- **On a conclusion**: "archive" (sessions stop receiving it, and it moves to the folded "Archived" list)
  or "restore".
- **On a note from another topic**: its fate. "make a debt" turns it into an open debt of this topic with
  the note's text, "noted" says you have taken it into account, and "obsolete" that it no longer matters.
  "back to inbox" makes it undecided again, except for a note that became a debt (its debt carries on).
  The inbox lists the undecided notes, and they are what its count, the count on the Debts tab and a
  dot's tooltip count; the decided ones are in the folded "Decided" list.
- **In the Settings tab**: add, change or remove a link (see [Links between topics](#links-between-topics)),
  see which topics look at this one, and choose the topic's colour. The description is shown there as the
  card file has it.

**A deferred debt opens again on its date.** From that day on, the card lists it among the open debts
("was deferred until ..., the date has passed"), the counts include it, and the sessions that see it are
told so. The line in the card file still says "deferred until": the file is not rewritten.

**"new" marks** show what was added or changed on the card, items and links alike, since you last left the
topic. When the card has any, an asterisk follows the topic's name; its tooltip says when you last left
the topic. Details:

- A stay of less than two seconds on a topic does not count as a visit.
- Changes you make yourself on the page are never "new".
- In a topic you create on the page nothing is new; in one created by a session, everything it holds is new
  until you have visited it.

## Working the card

**Who and why.** The head line of every item says who changed it last and when, in short words:
"dropped · by check · 2 Dec", "archived · manually · 2 Nov", "became debt [11] · by session · 2 Dec",
or "checked 2 Dec" on an open debt or a conclusion that a check found still true. "Manually" is you on
the page, "by session" the topic's session on its own, "by check" and "by build" the session answering
one of the requests below. When a reason was given, these words are a button: a click, Enter or Space
opens a small box with the reason and, under it, who and the full time; Esc, a click elsewhere or a
second click closes it. An item closed before this was recorded shows its status and day alone ("done ·
2 Mar").

**Requests to the session**, only with the terminal in the map window:

- "check" on an open or deferred debt: the session looks whether it is still needed. It marks the debt
  done only with evidence (a commit, a file, a command's result), drops it when it has lost its meaning,
  and otherwise keeps it (the debt stays as it was, marked "checked"), always with the reason.
- "build" on an open debt: the session implements it and marks it done with what was done, or says in
  one line what is missing.
- "check all" at the top of the Debts column: one request for all open debts, which the session ends
  with one line such as "checked 12: 3 done, 2 dropped, 7 kept". While it is there, the single debts'
  "check" does nothing (their "build" still works).
- "check" on a conclusion that holds, and "check all" at the top of the Conclusions tab: the session
  confirms each conclusion that still holds (marked "checked", with why) and archives each one that does
  not, with the reason ("replaced by [M]" when a newer conclusion replaces it).
- "process" at the top of the Inbox: the session decides the fate of every undecided note. With no
  undecided note it reads "processed" and does nothing.

A request is one line of text that starts with "Konvolut request:" and names the exact konvolut
commands to run (see [Card commands for topic sessions](commands.md#card-commands-for-topic-sessions)).
The map types it into the topic's terminal and presses Enter, as if you had typed it, so you watch the
session work on it in the terminal on the left and can argue with its verdict there. A busy session gets
it at once: Claude Code queues it and shows it to the agent at its next step. A line next to the button
(under the heading for a whole column) says where the request is: "waiting to be sent", "sending...",
"sent to the session", or:

- "opening the session...": the topic had no open session, so the map opened it at once (in the
  background if you have moved on to another topic) and sends the request once Claude Code is ready;
- "held: the session is asking you something": a question, a plan or a permission waits for your
  answer, and typed text would answer it, so the request waits until it is answered;
- "held: the session is starting, or shows a menu or a dialog": no input box is on its screen;
- "held: you have unsent text in the session's input": the request waits until you send or clear it.

A sent request stays on the card until every item it named has changed there since (the session's
verdict, or a change of your own), or until the session closes; a build the session could not finish
leaves its debt as it was, so its line stays until you forget it. The small x on the line withdraws a
request that is held, or forgets one that was sent (the session keeps it). The same request cannot be
made twice while its line is there: its button says so in its tooltip and does nothing, as does a
button with nothing to do. A request that waits is made again from the card right before it is typed,
so it names the items as they are then.

A request that cannot be sent is removed, and the message bar says why, for example: the card changed
while it waited and left it nothing to do (you decided the only undecided note yourself), the session
did not open within 30 seconds, the terminal stopped answering for 30 seconds, or a dialog opened or you
typed in the session while the request was being typed. In those last two cases nothing is pressed, and
the request's text may be left in the session's input or in a question's answer field. Requests are kept
in the map server's memory only: when the server restarts, the held ones are lost (click again; the sent
ones are already in the session).

With the kitty terminal the request buttons are not shown: before the map types into a session it
reads the session's input box from the screen, which it can do only with tmux so far. Everything else
in this section works with kitty too.

Sessions learn the commands from their start-up text. A session that was already running when
Konvolut was updated is told about them once: with your next message, or when it is resumed or its
conversation is compacted, whichever comes first.

## Links between topics

Topics are not isolated: a link from topic A to topic B says how much A sees of B.

| mode | what A's session gets from B |
|---|---|
| sees everything | B's conclusions, B's open debts, the path to B's earlier conversation, and B's own Claude Code conversation with its helpers (subagents), through `konvolut read B` |
| sees only conclusions | B's conclusions |
| occasionally looks into the data | one line: what B is about and where its card is |

**In short, who is told when a card changes.** A change reaches the sessions below with your next message
to each of them (or when a session is resumed or compacted), not at the moment it happens. Only the page
itself updates live.

| what changed | which sessions are told |
|---|---|
| a conclusion of topic B (added, archived, replaced) | the sessions of the topics that see everything or only conclusions in B |
| a debt of topic B (added, closed, dropped, deferred, reworded) | only the sessions of the topics that see everything in B |
| a note in B's inbox | only B's own session: no other topic sees B's inbox |
| anything you change on B's card on the page | B's own session, and the sessions above for a conclusion or a debt |

A session that only occasionally looks into B's data is told none of this: it knows where B's card file
is and reads it when it needs to.

When a session gets it:

- When it starts (and after a resume or a compaction), a session gets the fresh card of its topic and
  what it sees in other topics.
- Before each of your messages it gets only what changed since then: new conclusions and debts in the
  topics it sees, changed links, new notes. When nothing changed, nothing is added.
- Archived conclusions are never sent, and notes come with the request to decide at once what becomes of
  each one (see [Working the card](#working-the-card)).
- **When something stops holding:** a session is told when a conclusion of a topic it sees, which it has
  already received, is archived or replaced, and, when it sees everything in that topic, when one of its
  debts is closed, dropped or deferred. It is told with your next message, or in its fresh start text when
  it is resumed or compacted first. The line says who did it and why (for a replacement, the text of the
  new conclusion) and asks the session to stop relying on the item and to check what in its own topic rests
  on it. A debt reworded by hand under its number is named once, in one line that says how it reads now;
  any other line deleted or reworded by hand in that card is only counted. A link you remove is named the
  same way: the session is told that it no longer sees that topic.
- **Changes on its own card:** a session is told what you change on its own topic's card on the page: a
  conclusion you archive, restore or add, a debt you close, defer, reopen or add (and one whose deferral
  date has passed), a note you decide or send back to the inbox. A line reworded by hand under the same
  debt number is named too, and a line deleted by hand is counted. What the session did with its own
  commands is not repeated to it, even when you changed something else on the card in between.
- **When it is told:** all of this comes with your next message, or in the fresh start text when the
  session is resumed or compacted first, whichever is earlier. An idle session hears nothing until then:
  nothing wakes it.
- **Told once, and only what it saw:** an item counts as told only when its whole line reached the
  session. Texts are kept under Claude Code's 10 000 character limit for hook output: long lists show their
  latest items and name the command that shows the rest; a list of what stopped holding or of changes on
  its own card shows its first items, and the rest comes with the next message.
- **Looking it up:** in a session, `konvolut read --card` shows all that holds now on its own topic's card,
  numbered, with what it sees in other topics, and `konvolut read TOPIC_ID --card` all that holds in a
  topic it has a link to, as that link shows it (see
  [Reading a topic's card](commands.md#reading-a-topics-card)).

**To link two topics**, open topic A and its card's Settings tab. Under "What this topic sees", choose
topic B (type to filter the list), choose the mode, and press "Link": A now sees B. Each link there has a
switch between the three modes (all, conclusions, sometimes) and a button that removes it. "Who looks at
this topic" lists the links in the other direction.

Links between existing topics are made only on the page; no command makes them. A new topic gets a link
to the topic it was created from, in the mode chosen in the form or with `--mode`, and an import can add
links too.

## Referring to a topic in a message

In a topic session, typing `#` in Claude Code's input box lists the map's other topics, the way `@` lists
files. Each row shows `#id`, the topic's short name and what your topic sees in it ("sees everything",
"sees only conclusions", "occasionally looks into it" or "no link"). Typing more narrows the list: first the
topics whose id starts with what you typed, then those whose short or full name contains it. Taking a row
writes `#id` into your message, and the list then offers the three kinds of reference for that topic:

| you write | what the session gets with this message |
|---|---|
| `#garden` | what your topic's link to Garden shows; with no link, Garden's conclusions |
| `#garden:all` | what a "sees everything" link shows: Garden's conclusions, its open debts, and its conversation through `konvolut read garden` |
| `#garden:conclusions` | Garden's conclusions |
| `#garden:sometimes` | what Garden is about and where its card is |

A space or any other typing ignores the offered kinds, so `#garden` stays a plain reference.

- **For this message only.** A reference changes no link on the map. Until your next message, the session
  may also read the topic with `konvolut read` as the reference allows (its card; with `all` also its
  conversation), even without a link; your next message ends that. A message you send while the agent is
  still working (Claude Code queues it) does not: the answer in progress keeps that access, and the queued
  message's own references are added to it. An answer you stopped with Esc counts as finished.
- **No news later.** The session is not told what changes later in a topic it only referred to: that is
  what a link is for. What it already gets through a link stays as it was.
- **What is ignored:** your own topic, ids that are not on the map, `#` inside a word or a web address, and
  an escaped `\#`. Ids are lower case, as the list writes them: a hand-typed `#Garden` is not a reference.
  The kind may be written in any case (`#garden:All`); any other word after the colon leaves a plain
  reference. Several references to one topic in one message: the one that shows the most counts.
- **Size.** The text added for references takes at most half of the room Claude Code gives a hook's text.
  With many references, long lists are shortened and then left out, and every topic keeps its heading,
  what it is about and the command that shows the rest. With very many (about 15 or more), the topics that
  do not fit are listed by id with that command.
- **Without the list.** References typed by hand work in every session. The list itself needs Claude Code
  2.1.292 or newer (it is a Claude Code mod that Konvolut gives each session), in a session Konvolut started
  after the update: an open session gets it when it is started again.

## Moving around the map

Keys:

- **On the map**, the arrow keys move between topics, and N opens the new-topic form.
- **In the terminal**, Ctrl+Alt+arrows and Ctrl+Alt+N do the same.
- Shortcuts follow the physical keys, so they also work in a non-Latin keyboard layout.
- **Holding Shift** on the map shows, next to each neighbouring topic, the arrow key that leads to it; the
  arrow keys still move while Shift is held.
- **0** brings back the automatic view.
- **Ctrl+F** opens the search over the conversations, on the map and in the terminal alike (see
  [Search](#search)).
- With the terminal in the map window: **Ctrl+Alt+Space** moves the keyboard between the terminal and the
  map (both ways); **M** hides Konvolut (the button on the bar, or Ctrl+Alt+Space in the terminal, brings
  it back); **Ctrl+Tab, Ctrl+Shift+Tab and Ctrl+Alt+1 to 9** switch between the tabs of the open sessions
  above the terminal, from the map and from the terminal alike (see [Session tabs](terminal.md#session-tabs)).

Mouse:

- Clicking a dot (or the key cap beside one) makes its topic current; with the terminal in the map
  window it also puts the keyboard into that topic's terminal, as clicking its tab does. A click on an
  empty spot of the map gives the map the keyboard.
- The mouse wheel zooms.
- Pressing on an empty spot and dragging moves the map. With Space held, dragging moves the map from
  anywhere, also from a dot (which then stays in place).
- A double click on an empty spot, the 0 key or "Reset view" brings back the automatic view.
- Dragging a dot moves it: its centre snaps to an invisible grid of 20 canvas units, on which new topics
  are placed too.

## Search

**Ctrl+F** opens a search over the conversations of the map, wherever the keyboard is: on the map, in a
field of the card, or in the terminal of the map window (there Ctrl+F belongs to Konvolut, see
[How the terminal behaves](terminal.md#how-the-terminal-behaves)).

- **What it searches**: your messages as the Conversation tabs show them, imported earlier messages and
  the topics' own sessions alike. With **"Also in the agent's answers"** checked it searches the agent's
  answers too, again as the Conversation tab shows them (how each turn's answer ended). An automatic summary
  (the text Claude Code writes when a conversation grows too long) is never found as one of your messages.
- **Where**: **"All topics"** searches every topic of the map and finds each message once, under the topic it
  belongs to, even when other topics list it too. **"This topic"** searches what the current topic's
  Conversation tab shows, the messages it lists from neighbouring topics included. The browser remembers
  both choices; the first time, it is all topics, without the answers.
- **How it matches**: every word you type must occur in the same message (the same message of yours, or the
  same answer), in any order and any letter case, also inside a longer word ("bed" finds "beds"). Words of a
  single character ("a", "I") are left out, since nearly every message has them: they are not required and
  not marked, so the search needs at least one word of two or more characters. It searches as you type.
- **The results**: the newest first, at most 100; the line above them says how many messages in how many
  topics were found. Each row shows the topic, the message's number as the Conversation tab names it, its
  date, whether the words were found in your message ("You") or in the answer ("Agent"), and the text round
  the first word found, with the words marked.
- **Reading one**: a click on a row, or Enter on it, opens the whole message and the agent's answer under
  it; another click folds it. **"Go to topic"** under an open message makes its topic current, as clicking
  its dot does.
- **Keys**: Down from the field goes to the first result, Down and Up move between the results, and Up on
  the first one goes back to the field. **Esc** closes the search and gives the keyboard back to where it
  was, to the terminal when it was opened there. Ctrl+F while it is open selects the text of its field.
  While it is open, the map's other keys do nothing.
- **Closed and opened again**, it still has your words and the results, and searches again.

The search does not look into the card items, the agent's texts between its tool calls, the conversations
of its helpers (subagents), or Claude Code sessions of the project folder that are not on the map.

## Marks on the dots

Marks on a topic's dot show what its agent is doing. The **Legend** button in the corner of the map
explains the lines and marks, and hovering a dot lists them in words.

- **A turning ring.** While the agent is working on your message, a ring in the topic's colour turns round
  its dot, bright at its head and fading to its tail (if your system asks for reduced motion, the dot gets
  a dashed rim instead).
  - It stops when the agent has finished its answer, when the answer ended on an error, when you stopped
    the agent with Esc, or while it waits for you (next point).
  - A session that is started or resumed (for example after it was closed in the middle of an answer)
    shows no ring until you write to it.
- **A red dot with a white "?"** sits at the lower left of the circle, sending out small red waves, when
  the agent asks you something: a question, a plan to approve, or a permission it needs.
  - It is not shown on the current topic, whose terminal shows the question, and comes back if you leave
    the topic without answering.
  - It goes when you have answered a question or a plan, when you pressed Esc or wrote a new message, when
    the turn ended, or when the session was closed.
  - A permission you give leaves no trace of its own in the session's file: its "?" goes only when the
    allowed command has finished (so it stays while a long command runs), or at once when you refused it.
  - A permission a helper agent (a subagent) asks for is not in the main session's file at all: that "?"
    stays until the turn ends or you write again.
  - A helper that runs in the background cannot ask you: Claude Code refuses such a call by itself, but
    the "?" shows all the same, until the turn ends or you write again.
- **A smaller red dot** at the same place, with the same waves, when the agent has answered and you have
  not looked at its topic since (the "?" goes first). It goes when you open the topic (a stay of less than
  two seconds does not count, as for the "new" marks on the card). Hovering the topic's dot shows the time
  of the answer, with its date if it was not today.
- **A number on the dot** while background tasks of the session run (commands, monitors, agents, workflows
  or tool calls it moved to the background): their count, "9+" above nine. The ring turns too, also when
  the agent itself has finished its answer. Only tasks started since the session was last started count:
  none survives its Claude Code process. A session that Claude Code moves to a new file (you send it to the
  background with `/bg`, or it forks it, as seen after a new `/login`) counts the tasks it starts from then
  on.
- **The number of open debts** at the upper right of the dot (a quiet 0 when there are none).
- **The word "starting" or "queued"** under the topic's name while its session is starting or waits its
  turn (see [When sessions start](#when-sessions-start)).
- **Dimmed dots**: topics that are not linked to the current topic, in either direction.
- **Lines**: only the current topic's links are drawn, one line per linked topic, in one of three line
  styles for the three modes. The arrow points to the topic the current one looks at, or to the current
  topic from a topic that looks at it, and the two directions have colours of their own; for a link both
  ways, each half of the line is one direction.

Hovering a dot also says whether its topic's session is open (its tab, with the kitty terminal), its
number of open debts and undecided notes (notes whose fate is not decided yet), and the marks above. Sessions opened by an older version of
Konvolut may show none of these marks until they are started again (see [Updating](install.md#updating)).

## When sessions start

New sessions start one at a time, in the order you open their topics, and a session starts only for a
topic you stay on: walking past topics with the arrow keys starts nothing.

- How long you have to stay is the `dwell` setting, 1.2 seconds unless `config.json` says otherwise (see
  [config.json](files-and-configuration.md#configjson)).
- While a session waits or starts, its dot says "queued" or "starting".
- When `konvolut start` starts the map, the map's default topic becomes current, so its session starts
  (with the kitty terminal, it is the first tab).
- A topic you create in the new-topic form becomes current and its session starts by itself. One created
  by a session's `konvolut new` starts when you open it.
- With the terminal in the map window, a new session waits up to five seconds for its terminal to appear
  in the window before Claude Code starts, so that it starts at the right size.
