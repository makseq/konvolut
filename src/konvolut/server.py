"""The map server: the HTTP API of the canvas page and the static page itself.

It owns nothing exclusively: state.json and the cards are re-read whenever they changed on
disk, so a card changed by a session command or by hand shows up on the canvas within a second.
It listens on 127.0.0.1 only and accepts POST bodies only as application/json, so a plain
cross-site form cannot switch tabs or change the cards.

GET  /api/state           the map, live numbers per topic (also: is its agent working, does it wait for the
                          owner's answer, its running background tasks, has it answered since the owner last
                          looked), the launcher state and what the page needs to show the terminal ("term":
                          its kind; for the embedded terminal also the port of ttyd and the access token of
                          its frames). "open" lists the topics with an open session in the terminal's order,
                          for tmux the order the sessions were opened in, and "open_in_order" says so (an
                          older server sorted them by name). "settings": the settings all maps share (the
                          terminal's look: settings.py), as kept, with the defaults of what is not kept.
                          "requests": {topic id: [{id, kind, num, state, reason, label}]} of the topics that have
                          requests from the card's buttons (delivery.py)
GET  /api/card?id=        the card of one topic, with "new" marks; each item has its number and who changed it
                          last, when and why (by, at, why); a conclusion its state (active, archived), a note
                          its fate (undecided, noted, obsolete, debt) and, for an older page, its status (new
                          while undecided, else read)
GET  /api/history?id=     imported past messages and the topic's own session
GET  /api/search?q=&id=   keyword search (search.py) in what the Conversation tab of topic `id` shows, or with all=1
                          in the messages of every topic (each once); with answers=1 in the agent's answers too:
                          {q, words, short (no word of two or more characters: nothing searched), total, topics
                          (with a hit), hits (the newest 100), session_labels}
GET  /api/message?id=&msg= one message of the topic's Conversation tab, to read a hit in full
POST /api/focus           {id, source}            make a topic current (start its session if needed)
POST /api/move            {dir, source}           move to the arrow-key neighbour
POST /api/topic/create    {name, thought, mode, from}
POST /api/topic/place     {id, x, y}
POST /api/topic/color     {id, color}             the topic's own colour, an index into the page's palette;
                                                  null: its family's colour again
POST /api/topic/rename    {id, name}              the topic's full name (state.rename_topic)
POST /api/topic/delete    {id, session}           delete the topic; session: true deletes Claude Code's files of its
                                                  own conversation too (App.api_delete)
POST /api/link/set        {from, to, mode}
POST /api/link/remove     {from, to}
POST /api/debt/add        {id, text}
POST /api/debt/status     {id, num, key?, status, until?}   written as the owner's change ("by owner")
POST /api/conclusion/add  {id, text}
POST /api/conclusion/state {id, key, num?, state}  archived or active (restored), by the owner
POST /api/note/fate       {id, key, num?, fate}   undecided, noted, obsolete or debt, by the owner
POST /api/note/read       {id, key}               an older page's "mark read": noted, by the owner
POST /api/note/debt       {id, key}               an older page's "make a debt": the fate debt, by the owner
                                                  (a num with a key is refused when the item with that number
                                                  now has another key: the card changed under the page)
POST /api/request         {id, kind, num?, key?}  ask the topic's session (kind: check_debt, build_debt, check_debts,
                                                  check_conclusion, check_conclusions, process_inbox; num and key name
                                                  the item of the first three); only the embedded terminal
POST /api/request         {id, cancel}            withdraw a held request, or forget a sent one (the session keeps it)
POST /api/ui              {action}                ask the page to open the new-topic form ("new_topic")
                                                  or to give the keyboard to the map ("focus_map")
POST /api/settings        {terminal}              keep the terminal's look for all maps (settings.py): the
                                                  whole object, unknown keys dropped, a bad value refused
GET  /, /<file>           the files of the web folder
"""
import datetime
import errno
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import cards, claude, context, search, sessions, settings
from .delivery import Delivery
from .errors import KonvolutError
from .history import TopicHistory
from .launcher import Launcher
from .state import COLORS, MODE_ORDER, MODES, MapState, create_topic, delete_topic, own_color, rename_topic
from .storage import file_sig
from .terminal import KittyTerminal, TmuxTerminal, read_token
from .visits import Visits, link_fp

CONTENT_TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.ico': 'image/x-icon',
    '.woff2': 'font/woff2',
}
CARD_ACTIONS = ('/api/debt/add', '/api/debt/status', '/api/conclusion/add', '/api/conclusion/state', '/api/note/fate',
                '/api/note/read', '/api/note/debt')
LOOPBACK_NAMES = ('127.0.0.1', 'localhost', '[::1]')


def log(msg):
    sys.stderr.write(time.strftime('%H:%M:%S ') + msg + '\n')
    sys.stderr.flush()


class App:
    """Everything the server knows: the map, the cards, the visits, the launcher and the requests to sessions."""

    def __init__(self, inst, terminal=None):
        self.inst = inst
        self.map = MapState(inst)
        if terminal is None:
            terminal = (TmuxTerminal(inst.tmux, inst.tmux_sock, inst.tmux_conf) if inst.terminal_kind == 'embedded'
                        else KittyTerminal(inst.kitten, inst.sock))
        self.terminal = terminal
        self.history = TopicHistory(inst)
        self._cards = {}
        self._interrupts = {}
        self._answers = {}
        self._tasks = {}
        self.visits = Visits(inst.visits_path, self.fingerprints, lambda tid: self.map.topics().get(tid),
                             lambda tid: context.activity_time(inst, tid, 'stop'))
        self.launcher = Launcher(inst, self.map, self.terminal, lambda t: claude.topic_command(inst, t),
                                 self.visits.commit)
        self.settings = settings.Cached(inst.settings_path)
        self.delivery = Delivery(inst, self.map, self.terminal, self.launcher, lambda tid: self.card(tid)[0],
                                 self.waiting)

    def start(self, launcher_thread=True):
        """The default topic becomes current; topics never seen before are seen as they are now. launcher_thread:
        start the threads that open sessions and deliver requests (tests run them by hand)."""
        self.launcher.current = self.map.current()['default']
        for tid in list(self.map.topics()):
            self.visits.baseline(tid)
        if launcher_thread:
            self.launcher.start_thread()
            self.delivery.start_thread()

    # ---------- cards ----------

    def card(self, tid):
        """(parsed card or None, file signature), re-read when the file changed. Items that have their number
        only in memory (lines from before items had numbers, or added by hand) get it written first
        (cards.ready_card), so a number the page shows is the one in the file; the signature stays that of the
        file as read, so the card written then is read once more with the next call."""
        p = self.inst.card_path(tid)
        sig = file_sig(p)
        c = self._cards.get(tid)
        if c and c[0] == sig:
            return c[1], sig
        cd = cards.ready_card(self.inst, tid) if sig else None
        self._cards[tid] = (sig, cd)
        return cd, sig

    def fingerprints(self, tid):
        """Everything on the topic's card that can be "new": items and links."""
        cd, _ = self.card(tid)
        fps = cd.fingerprints() if cd else set()
        fps.update(link_fp(l) for l in self.map.current()['links'] if tid in (l['from'], l['to']))
        return fps

    def card_view(self, tid):
        by_id = self.map.topics()
        t = by_id[tid]
        cd, sig = self.card(tid)
        seen = self.visits.seen(tid)
        day = cards.today()

        def who(it):
            return {'at': it['at'], 'by': it['by'], 'why': it['why']}
        conclusions = [{'key': it['key'], 'num': it['num'], 'date': it['date'], 'text': it['text'],
                        'new': it['fp'] not in seen, 'state': it['state'], 'verb': it['verb'], **who(it)}
                       for it in (cd.items('conclusions') if cd else [])]
        debts = [{'num': it['num'], 'key': it['key'], 'state': cards.debt_state(it, day), 'status': it['status'],
                  'until': it['until'], 'date': it['date'], 'text': it['text'], 'new': it['fp'] not in seen, **who(it)}
                 for it in (cd.items('debts') if cd else [])]
        notes = [{'key': it['key'], 'num': it['num'], 'date': it['date'], 'from': it['from'],
                  'status': 'new' if cards.note_fate(it) == 'undecided' else 'read', 'fate': cards.note_fate(it),
                  'debt': it['fnum'],
                  'from_label': (by_id[it['from']]['label'] if it['from'] in by_id else it['from_label'] or it['from']),
                  'text': it['text'], 'new': it['fp'] not in seen, **who(it)}
                 for it in (cd.items('inbox') if cd else [])]
        links = self.map.current()['links']
        sees = [{'to': l['to'], 'label': by_id[l['to']]['label'], 'name': by_id[l['to']]['name'],
                 'family': by_id[l['to']]['family'], 'color': own_color(by_id[l['to']].get('color')),
                 'mode': l['mode'], 'new': link_fp(l) not in seen}
                for l in links if l['from'] == tid and l['to'] in by_id]
        seen_by = [{'from': l['from'], 'label': by_id[l['from']]['label'], 'name': by_id[l['from']]['name'],
                    'family': by_id[l['from']]['family'], 'color': own_color(by_id[l['from']].get('color')),
                    'mode': l['mode'], 'new': link_fp(l) not in seen}
                   for l in links if l['to'] == tid and l['from'] in by_id]
        for lst in (sees, seen_by):
            lst.sort(key=lambda x: (MODE_ORDER[x['mode']], x['label']))
        return {'ok': True, 'id': tid, 'label': t['label'], 'name': t['name'], 'family': t['family'],
                'about': cd.about() if cd else '', 'file': self.inst.card_path(tid), 'sig': sig,
                'last_visit': self.visits.baseline(tid)['at'], 'today': day.isoformat(),
                'conclusions': conclusions, 'debts': debts, 'notes': notes, 'sees': sees, 'seen_by': seen_by}

    # ---------- the whole map ----------

    def interrupted_at(self, t):
        """When the owner last stopped the topic's agent with Esc (no hook tells), re-read when its session
        file changed."""
        path = sessions.session_path(self.inst.session_dir(), t['session'])
        sig = file_sig(path)
        c = self._interrupts.get(path)
        if not c or c[0] != sig:
            c = self._interrupts[path] = (sig, sessions.interrupted_at(path) if sig else None)
        return c[1]

    def mark_path(self, t, mark):
        """The session file an ask or start mark refers to: the one Claude Code was writing then (after /clear it
        goes on in a new file under a new id), or the topic's own when the mark does not say."""
        sid = mark.get('session')
        return sessions.session_path(self.inst.session_dir(), sid if isinstance(sid, str) and sid else t['session'])

    def answered(self, t, ask):
        """Whether the session file shows the owner's answer to the question of this ask mark (no hook tells),
        re-read when the file changed until the answer is there."""
        path = self.mark_path(t, ask)
        offset = ask.get('offset') if type(ask.get('offset')) is int else None
        mark = (ask['time'], ask.get('tool_use_id'), ask.get('tool_name'), bool(ask.get('subagent')), offset)
        sig = file_sig(path)
        c = self._answers.get(path)
        if not c or c[0] != mark or not c[2] and c[1] != sig:
            c = self._answers[path] = (mark, sig, bool(sig) and sessions.question_answered(path, *mark))
        return c[2]

    def background(self, t):
        """How many background tasks the topic's session runs, counted since its process started (no mark of
        that start: none); the session file is read on from where the last count stopped."""
        start = context.activity_mark(self.inst, t['id'], 'start')
        if start is None:
            return 0
        offset = start.get('offset') if type(start.get('offset')) is int else 0
        return sessions.background_tasks(self.mark_path(t, start), start['time'], offset, self._tasks)

    def project_name(self):
        """The name of the project folder the topic sessions run in (the map's workdir), shown in the page's header;
        '' when the sessions run in the home folder (no project was given)."""
        wd = self.inst.workdir
        return '' if wd == os.path.abspath(os.path.expanduser('~')) else os.path.basename(wd.rstrip(os.sep))

    def waiting(self, t):
        """Whether the topic's agent waits for the owner's answer to its question, a plan to approve or a permission
        (ask it of an open session: a kitty tab or a tmux session): from its ask mark until the answer, an Esc, the
        owner's next message or the end of the turn. Text typed into the session now would answer it."""
        prompt = context.activity_time(self.inst, t['id'], 'prompt')
        stop = context.activity_time(self.inst, t['id'], 'stop')
        ask = context.activity_mark(self.inst, t['id'], 'ask')
        waiting = ask is not None and all(m is None or m < ask['time'] for m in (prompt, stop))
        if waiting:
            esc = self.interrupted_at(t)
            waiting = (esc is None or esc <= ask['time']) and not self.answered(t, ask)
        return waiting

    def agent(self, t, is_open, current):
        """The topic's agent as the map shows it: waiting for the owner's answer to its question (only an open
        session, see waiting), working on the owner's message (not while it waits), its running background tasks,
        and an answer the owner has not looked at yet (one that came after he last left the topic). The current
        topic reports its question too: the map does not show it there, but the agent is not working meanwhile."""
        prompt = context.activity_time(self.inst, t['id'], 'prompt')
        stop = context.activity_time(self.inst, t['id'], 'stop')
        waiting = is_open and self.waiting(t)
        working = is_open and not waiting and prompt is not None and (stop is None or prompt > stop)
        if working:
            esc = self.interrupted_at(t)
            working = esc is None or esc <= prompt
        seen = self.visits.reply_seen(t['id'])
        return {'working': working, 'waiting': waiting, 'background': self.background(t) if is_open else 0,
                'replied': t['id'] != current and stop is not None and (seen is None or stop > seen),
                'replied_at': (datetime.datetime.fromtimestamp(stop).strftime('%Y-%m-%dT%H:%M:%S')
                               if stop is not None else None)}

    def history_count(self, tid):
        t = self.map.topics().get(tid)
        return self.history.count(t) if t else 0

    def snapshot(self):
        L = self.launcher
        with L.cond:
            # listed under the launcher's lock: a list taken while a tab opens still shows the previous tab
            # as active, and sync would pull the current topic back to it
            tabs = self.terminal.tabs()
            L.sync(tabs)
            # the map is taken once, after the sync (which may reload it): topics and version always match
            st, by_id, nb, version = self.map.view()
            # in the terminal's order: for tmux the order the sessions were opened in (the page's tabs)
            open_ids = list(dict.fromkeys(x['topic'] for x in tabs or [] if x['topic'] in by_id))
            day = cards.today()
            tlist = []
            for t in st['topics']:
                cd, sig = self.card(t['id'])
                s = cards.card_summary(cd, day)
                tlist.append({'id': t['id'], 'label': t['label'], 'name': t['name'], 'family': t['family'],
                              'color': own_color(t.get('color')), 'x': t['x'], 'y': t['y'],
                              'msg_count': t.get('msg_count') or 0, 'neighbours': nb.get(t['id'], {}),
                              'open': s['open'], 'unread': s['unread'],
                              'card': sig, **self.agent(t, t['id'] in open_ids, L.current)})
            return {'version': version, 'default': st['default'], 'canvas': st['canvas'],
                    'families': st['families'], 'modes': MODES, 'topics': tlist, 'links': st['links'],
                    'current': L.current, 'history_count': self.history_count(L.current), 'open': open_ids,
                    'open_in_order': True, 'project': self.project_name(),
                    'terminal': tabs is not None, 'launching': L.launching, 'queue': list(L.queue),
                    'sessions': len(open_ids), 'notice': L.current_notice(tabs), 'term': self.term_view(),
                    'settings': self.settings_view(), 'requests': self.delivery.view(),
                    'ui': {'n': L.ui['n'], 'action': L.ui['action'], 'age': time.time() - L.ui['at']}}

    def term_view(self):
        if self.inst.terminal_kind != 'embedded':
            return {'kind': 'kitty'}
        # the token is read each time: `konvolut start` writes a new one whenever it starts ttyd
        return {'kind': 'embedded', 'port': self.inst.terminal_port, 'token': read_token(self.inst.token_path)}

    def settings_view(self):
        """The settings as kept, and what the page shows and the terminal gets for what is not kept: the options
        ttyd starts with without them (config.json's terminal_options over TERMINAL_OPTIONS) and ttyd's theme."""
        opts = self.inst.terminal_options
        family = opts.get('fontFamily')
        defaults = {'theme': settings.themes()[0], 'fontFamily': family if isinstance(family, str) else None,
                    'fontSize': settings.option_number(opts.get('fontSize')),
                    'lineHeight': settings.option_number(opts.get('lineHeight', 1))}
        palette = settings.option_palette(opts.get('theme'))
        if palette:
            defaults['palette'] = palette      # the map's own theme: the terminal's colours while none is chosen
        return dict(self.settings.get(), defaults=defaults)

    def history_view(self, tid):
        past, labels = self.history.archive()
        return {'ok': True, 'id': tid, 'messages': past.get(tid, []),
                'new_work': self.history.own(self.map.topics()[tid]), 'seeded': bool(past), 'session_labels': labels}

    # ---------- search (search.py): nothing is written ----------

    def search_sources(self, past, tid):
        """[(topic id, message)] a search looks through: what the Conversation tab of topic `tid` shows, or (tid None)
        the messages of every topic, each once. An imported message is taken under the topic that owns it (one that no
        topic owns, under the first that lists it); a topic's own session follows its imported messages, without the
        turns an import of that session put into the archive already (the same minute and text)."""
        topics = self.map.topics()
        if tid is not None:
            return [(tid, m) for m in past.get(tid, []) + self.history.own(topics[tid]) if isinstance(m, dict)]
        listed = [(t, m) for t in topics for m in past.get(t, []) if isinstance(m, dict)]
        owned = {m.get('msg') for _, m in listed if m.get('own')}
        taken, seen = {t: [] for t in topics}, set()
        for t, m in listed:
            if m.get('msg') not in seen and (m.get('own') or m.get('msg') not in owned):
                seen.add(m.get('msg'))
                taken[t].append(m)
        imported = {(str(m.get('ts') or '')[:16], str(m.get('user') or '').strip())
                    for ms in taken.values() for m in ms}
        out = []
        for t, topic in topics.items():
            out += [(t, m) for m in taken[t]]
            out += [(t, m) for m in self.history.own(topic)
                    if (str(m.get('ts') or '')[:16], str(m.get('user') or '').strip()) not in imported]
        return out

    def search_view(self, query, tid, answers):
        past, labels = self.history.archive()
        ws = search.words(query)
        short = not ws
        hits, total, topics = ([], 0, 0) if short else search.find(self.search_sources(past, tid), ws, answers)
        return {'ok': True, 'q': query, 'words': ws, 'short': short, 'total': total, 'topics': topics, 'hits': hits,
                'session_labels': labels}

    def message(self, tid, msg):
        """One message of the topic's Conversation tab, imported or of its own session; None when it has no such."""
        return next((m for _, m in self.search_sources(self.history.past, tid) if m.get('msg') == msg), None)

    # ---------- changes made on the canvas ----------

    def need_topic(self, data, key='id'):
        tid = str(data.get(key) or '')
        if tid not in self.map.topics():
            raise KonvolutError('No such topic: %s' % tid)
        return tid

    def api_create(self, data):
        near = self.need_topic(data, 'from')
        mode = data.get('mode') or 'conclusions_only'
        mode = None if mode == 'none' else mode
        t = self.visits.owner_change([near], lambda: create_topic(self.inst, str(data.get('name') or ''),
                                                                  str(data.get('thought') or ''), mode, near))
        self.map.invalidate()
        self.visits.mark_all_seen(t['id'])
        log('created %s next to %s (%s)' % (t['id'], near, mode))
        f = self.launcher.focus(t['id'], 'canvas')
        return dict(f, ok=True, id=t['id'], message='Created topic "%s".' % t['label'])

    def api_place(self, data):
        tid = self.need_topic(data)
        try:
            x, y = float(data.get('x')), float(data.get('y'))
        except (TypeError, ValueError):
            raise KonvolutError('The coordinates of the point are needed.')

        def fn(st):
            w, h = st['canvas']['width'], st['canvas']['height']
            for t in st['topics']:
                if t['id'] == tid:
                    t['x'] = int(round(min(max(x, 24), w - 24)))
                    t['y'] = int(round(min(max(y, 24), h - 48)))
                    return {'x': t['x'], 'y': t['y']}
        pos = self.map.mutate(fn)
        log('placed %s at %s' % (tid, pos))
        return {'ok': True, 'id': tid, **pos}

    def api_color(self, data):
        """The topic's own colour, or (null) its family's again. The state file changes, so the page draws the map
        anew with its next state answer, as after a move."""
        tid = self.need_topic(data)
        color = data.get('color', False)       # a request without it is refused, not taken as null
        if color is not None and own_color(color) is None:
            raise KonvolutError('A colour is a whole number from 0 to %d, or null for the family\'s colour.'
                                % (COLORS - 1))

        def fn(st):
            for t in st['topics']:
                if t['id'] == tid:
                    if color is None:
                        t.pop('color', None)
                    else:
                        t['color'] = color
        self.map.mutate(fn)
        log('colour of %s: %s' % (tid, 'the family\'s' if color is None else color))
        return {'ok': True, 'id': tid, 'color': color}

    def api_rename(self, data):
        tid = self.need_topic(data)
        t = rename_topic(self.inst, tid, str(data.get('name') or ''))
        self.map.invalidate()
        log('renamed %s: %s' % (tid, t['name']))
        return {'ok': True, 'id': tid, 'name': t['name'], 'label': t['label']}

    def api_delete(self, data):
        """Deletes a topic (the danger zone of the card's Settings tab). Under the launcher's lock, which every start of a
        session holds too, so no tab of it can open unseen: the topic leaves the map with its links, no session of it
        starts any more, and another topic becomes current if it was; its card and imported conversation go to
        deleted/<id>/ (state.delete_topic). Then its session in the terminal ends, and the marks the map kept of that
        session go. session: true also deletes Claude Code's files of the topic's own conversation (its session id),
        once the session has ended; a session that did not end in time keeps them. A conversation it went on in under
        another id (after /clear, /resume, or /bg, which runs it outside the terminal) is kept: it may still run, or be
        another topic's; the answer names it. So is its own conversation when another topic's session goes on in it (a
        /resume of it there). A session the map cannot end (a tab in kitty), or a terminal that does
        not answer, keeps the topic."""
        tid = self.need_topic(data)
        also_session = data.get('session') is True
        L = self.launcher
        near = [n for n in self.map.neighbours().get(tid, {}).values() if n]
        marks = [context.activity_mark(self.inst, tid, k) for k in ('start', 'ask')]
        with L.cond:
            tabs = self.terminal.tabs(fresh=True)
            if tabs is None and self.terminal.can_close:
                raise KonvolutError('The map terminal does not answer, so the session of %s cannot be ended: try '
                                    'again in a moment.' % L.label(tid))
            is_open = any(x['topic'] == tid for x in tabs or [])
            if is_open and not self.terminal.can_close:
                raise KonvolutError('Close the tab of %s in the terminal first: the map cannot end a session there.'
                                    % L.label(tid))
            if tid in L.queue:
                L.queue.remove(tid)
            t, folder = delete_topic(self.inst, tid)
            self.map.invalidate()
            moved = L.current == tid
            if moved:            # a neighbour on the map becomes current, else the default topic
                by_id = self.map.topics()
                L.set_current(next((n for n in near if n in by_id), self.map.current()['default']))
        if moved:
            L.focus(L.current, 'canvas')                # its session starts as after a click on its dot
        ended = self.terminal.close_tab(tid) if is_open else True
        for kind in ('prompt', 'stop', 'ask', 'start'):
            context.clear_activity(self.inst, tid, kind)
        for d, ext in ((self.inst.settings_dir, '.json'), (self.inst.startup_dir, '.md'),
                       (self.inst.delivered_dir, '.json'), (self.inst.refs_dir, '.json')):
            try:
                os.remove(os.path.join(d, tid + ext))
            except FileNotFoundError:
                pass
        self._cards.pop(tid, None)
        # another topic's session may go on in this conversation (a /resume of it there): then it stays
        used = [o for o in self.map.topics() for k in ('start', 'ask')
                if (context.activity_mark(self.inst, o, k) or {}).get('session') == t['session']]
        deleted = (also_session and ended and not used
                   and sessions.delete_session(self.inst.session_dir(), t['session']))
        later = list(dict.fromkeys(m['session'] for m in marks if m and isinstance(m.get('session'), str)
                                   and m['session'] != t['session'] and sessions.session_exists(self.inst.session_dir(),
                                                                                                m['session'])))
        log('deleted %s (card in %s%s)' % (tid, folder, ', its Claude Code session too' if deleted else ''))
        msg = 'Deleted topic "%s". Its card is kept in %s.' % (t['label'], folder)
        if also_session:
            msg += (' Its Claude Code session was deleted too.' if deleted else
                    ' Its Claude Code session is kept: it did not end in time.' if not ended else
                    ' Its Claude Code session is kept: the session of %s goes on in it.' % L.label(used[0]) if used else
                    ' It had no Claude Code session.')
        if also_session and later:
            msg += (' Its conversation went on in Claude Code session %s (after /clear or /bg); that one is kept.'
                    % ', '.join(later))
        return {'ok': True, 'id': tid, 'folder': folder, 'session_deleted': bool(deleted), 'message': msg}

    def api_link_set(self, data):
        a, b = self.need_topic(data, 'from'), self.need_topic(data, 'to')
        mode = data.get('mode')
        if a == b:
            raise KonvolutError('A topic cannot look at itself.')
        if mode not in MODES:
            raise KonvolutError('Unknown link mode.')

        def fn(st):
            for l in st['links']:
                if l['from'] == a and l['to'] == b:
                    l['mode'] = mode
                    return
            st['links'].append({'from': a, 'to': b, 'mode': mode})
        self.visits.owner_change([a, b], lambda: self.map.mutate(fn))
        return {'ok': True}

    def api_link_remove(self, data):
        a, b = self.need_topic(data, 'from'), self.need_topic(data, 'to')

        def fn(st):
            st['links'] = [l for l in st['links'] if not (l['from'] == a and l['to'] == b)]
        self.visits.owner_change([a, b], lambda: self.map.mutate(fn))
        return {'ok': True}

    def api_card_change(self, path, data):
        """The owner's change of a card on the page: written as his ("by owner"), and not "new" for him. An item is
        named by its key (a debt by its number); with a number and a key both, the number's item must still have
        that key (cards._item)."""
        tid = self.need_topic(data)
        name = self.map.topics()[tid]['name']
        inst = self.inst
        key = str(data.get('key') or '') or None
        try:
            num = None if data.get('num') is None else int(data.get('num'))
        except (TypeError, ValueError):
            raise KonvolutError('No debt number.' if path == '/api/debt/status' else 'Not an item number.')
        if path == '/api/debt/add':
            fn = lambda: cards.add_debt(inst, tid, str(data.get('text') or ''), name)
        elif path == '/api/conclusion/add':
            fn = lambda: cards.add_conclusion(inst, tid, str(data.get('text') or ''), name)
        elif path == '/api/debt/status':
            if num is None:
                raise KonvolutError('No debt number.')
            fn = lambda: cards.set_debt_status(inst, tid, num, str(data.get('status') or ''), data.get('until'),
                                               by='owner', key=key)
        elif path == '/api/conclusion/state':
            fn = lambda: cards.set_conclusion_state(inst, tid, str(data.get('state') or ''), 'owner', num=num, key=key)
        elif path == '/api/note/fate':
            fn = lambda: cards.set_note_fate(inst, tid, str(data.get('fate') or ''), 'owner', num=num, key=key)
        elif path == '/api/note/read':
            fn = lambda: cards.mark_note_read(inst, tid, str(data.get('key') or ''))
        else:
            fn = lambda: cards.note_to_debt(inst, tid, str(data.get('key') or ''))
        self.visits.owner_change([tid], fn)
        return {'ok': True, 'card': self.card_view(tid)}

    def api_request(self, data):
        """A request of a card's button to the topic's session (delivery.py), or (cancel) withdrawing one."""
        tid = self.need_topic(data)
        if 'cancel' in data:
            return self.delivery.cancel(tid, str(data.get('cancel') or ''))
        if not self.terminal.takes_requests:
            raise KonvolutError('Requests to a session work with the terminal in the map window, not with kitty.')
        if self.terminal.tabs() is None:
            raise KonvolutError('The map terminal is not running, so the request cannot reach the session.')
        try:
            num = None if data.get('num') is None else int(data.get('num'))
        except (TypeError, ValueError):
            raise KonvolutError('Not an item number.')
        return self.delivery.request(tid, str(data.get('kind') or ''), num, str(data.get('key') or '') or None)

    def api_settings(self, data):
        term = data.get('terminal')
        if not isinstance(term, dict):
            raise KonvolutError('The settings of the terminal are needed: {"terminal": {...}}.')
        bad = settings.bad_keys(term)
        if bad:
            raise KonvolutError('Not a value the terminal can take: %s.' % ', '.join(bad))
        settings.write(self.inst.settings_path, {'terminal': term})
        log('settings: %s' % json.dumps(self.settings.get()['terminal'], sort_keys=True))
        return {'ok': True, 'settings': self.settings_view()}

    def api_ui(self, data):
        if data.get('action') not in ('new_topic', 'focus_map'):
            raise KonvolutError('Unknown action.')
        self.launcher.request_ui(data['action'])
        return {'ok': True}

    def post(self, path, data):
        source = data.get('source') or 'canvas'
        if path == '/api/focus':
            return self.launcher.focus(str(data.get('id', '')), source)
        if path == '/api/move':
            return self.launcher.move(str(data.get('dir', '')), source)
        if path == '/api/topic/create':
            return self.api_create(data)
        if path == '/api/topic/place':
            return self.api_place(data)
        if path == '/api/topic/color':
            return self.api_color(data)
        if path == '/api/topic/rename':
            return self.api_rename(data)
        if path == '/api/topic/delete':
            return self.api_delete(data)
        if path == '/api/link/set':
            return self.api_link_set(data)
        if path == '/api/link/remove':
            return self.api_link_remove(data)
        if path in CARD_ACTIONS:
            return self.api_card_change(path, data)
        if path == '/api/request':
            return self.api_request(data)
        if path == '/api/ui':
            return self.api_ui(data)
        if path == '/api/settings':
            return self.api_settings(data)
        return None


# ---------- http ----------

def static_file(web_dir, path):
    """(bytes, content type) of a file of the web folder, or None."""
    rel = 'index.html' if path in ('', '/') else path.lstrip('/')
    root = os.path.realpath(web_dir)
    full = os.path.realpath(os.path.join(root, rel))
    ctype = CONTENT_TYPES.get(os.path.splitext(full)[1].lower())
    if not ctype or not full.startswith(root + os.sep) or not os.path.isfile(full):
        return None
    with open(full, 'rb') as f:
        return f.read(), ctype


class Handler(BaseHTTPRequestHandler):
    server_version = 'konvolut'

    @property
    def app(self):
        return self.server.app

    def log_message(self, fmt, *args):
        pass

    def send_body(self, body, ctype, code=200):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Cache-Control', 'no-store')
        # no page of another site may show the map in a frame of its own: the map holds the terminal, and a
        # hidden map under that page's own text would take the keys typed there (clickjacking)
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "frame-ancestors 'none'")
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, obj, code=200):
        self.send_body(json.dumps(obj, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8', code)

    def foreign(self):
        """True for a request addressed to another host name or sent by a page of another origin: with DNS
        rebinding a web page of another site reaches this server under its own host name. Requests without
        Origin (the command line, curl) are not from a web page and stay allowed."""
        hosts = {'%s:%d' % (h, self.server.server_address[1]) for h in LOOPBACK_NAMES}
        origin = self.headers.get('Origin')
        return ((self.headers.get('Host') or '').lower() not in hosts
                or (origin is not None and origin.lower() not in {'http://' + h for h in hosts}))

    def do_GET(self):
        if self.foreign():
            return self.send_json({'ok': False, 'message': 'forbidden'}, 403)
        url = urlsplit(self.path)
        path = url.path
        q = parse_qs(url.query)
        app = self.app
        try:
            if path == '/api/state':
                self.send_json(app.snapshot())
            elif path in ('/api/card', '/api/history', '/api/search', '/api/message'):
                tid = (q.get('id') or [''])[0]
                every = path == '/api/search' and (q.get('all') or [''])[0] == '1'
                if not every and tid not in app.map.topics():
                    return self.send_json({'ok': False, 'message': 'No such topic: %s' % tid}, 404)
                if path == '/api/search':
                    return self.send_json(app.search_view((q.get('q') or [''])[0], None if every else tid,
                                                          (q.get('answers') or [''])[0] == '1'))
                if path == '/api/message':
                    msg = (q.get('msg') or [''])[0]
                    m = app.message(tid, msg)
                    if m is None:
                        return self.send_json({'ok': False, 'message': 'No such message: %s' % msg}, 404)
                    return self.send_json({'ok': True, 'id': tid, 'message': m})
                self.send_json(app.card_view(tid) if path == '/api/card' else app.history_view(tid))
            elif not path.startswith('/api/') and (f := static_file(app.inst.web_dir, path)):
                self.send_body(f[0], f[1])
            else:
                self.send_json({'ok': False, 'message': 'not found'}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        if self.foreign():
            return self.send_json({'ok': False, 'message': 'forbidden'}, 403)
        path = self.path.split('?', 1)[0]
        # JSON only: a plain cross-site form cannot trigger tab switching or change the cards
        if not self.headers.get('Content-Type', '').startswith('application/json'):
            return self.send_json({'ok': False, 'message': 'Content-Type: application/json is required'}, 415)
        try:
            n = int(self.headers.get('Content-Length') or 0)
            data = json.loads(self.rfile.read(n) or b'{}')
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            return self.send_json({'ok': False, 'message': 'invalid JSON'}, 400)
        app = self.app
        try:
            res = app.post(path, data)
            if res is None:
                return self.send_json({'ok': False, 'message': 'not found'}, 404)
        except KonvolutError as e:
            res = {'ok': False, 'message': str(e)}
        except Exception as e:                 # noqa: BLE001 - report, keep serving
            log('%s %s failed: %r' % (path, data, e))
            return self.send_json({'ok': False, 'message': 'Map server error: %s' % e}, 500)
        if not res.get('ok'):
            log('%s %s -> %s' % (path, data, res.get('message')))
        res.setdefault('current', app.launcher.current)
        self.send_json(res)


def make_server(app, port, host='127.0.0.1'):
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.app = app
    return httpd


def serve(inst):
    app = App(inst)
    app.map.current()
    try:
        httpd = make_server(app, inst.port)
    except OSError as e:
        if e.errno == errno.EADDRINUSE:
            who = ('lsof -nP -iTCP:%d -sTCP:LISTEN' if sys.platform == 'darwin' else 'ss -ltnp | grep :%d') % inst.port
            sys.exit('Port %d is already in use: the map server is already running or another program uses the port. '
                     'Check: konvolut status   or   %s' % (inst.port, who))
        raise
    app.start()
    term = ('tmux socket %s, ttyd on port %d' % (inst.tmux_sock, inst.terminal_port) if inst.terminal_kind == 'embedded'
            else 'kitty socket: %s' % inst.sock)
    log('Konvolut server: http://127.0.0.1:%d  (%s%s)' % (
        inst.port, term, ', test mode KONVOLUT_CMD' if inst.test_cmd else ''))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
