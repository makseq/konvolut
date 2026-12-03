"""Konvolut: a long conversation split into topics, one Claude Code session and one card per topic.

Modules, from the bottom up:

  errors     the one exception type whose message is shown to people as it is
  storage    the write lock shared by all programs, atomic file replace, change signatures
  config     the instance home folder (state, cards, run files) and its settings
  cards      topic cards: lenient parser, renderer, card actions
  layout     geometry of the canvas: arrow-key neighbours, free spots for new topics
  state      the map (state.json): topics, links, link modes, creating a topic
  sessions   everything known about Claude Code's own (undocumented) session files
  history    what the Conversation tab shows: imported past messages and the topic's own session
  search     keyword search over the messages of the Conversation tabs (plain functions)
  context    the texts a topic session receives: start-up text, session start, per-prompt changes
  claude     how a topic session is started: command line, hooks and permission settings
  commands   the commands a topic session calls (conclude, debt, done, ...)
  migrate    bringing an old Claude Code session into a map: extract, check, apply
  visits     what is "new" for the owner since the last visit of a topic
  terminal   where topic sessions run: an interface, tmux (shown in the page by ttyd) and kitty
  launcher   switching topics and the start queue
  server     the HTTP API and the static web page
  desktop    start / stop / status of the server, the terminal and the browser window
  cli        the konvolut command line
"""

__version__ = '0.1.0'
