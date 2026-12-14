"""Switching topics and starting topic sessions.

New topic sessions start through a queue, one after another in order. A session starts only for
a topic the owner stays on for dwell seconds: passing through topics with the arrow keys starts
nothing. Switching to a tab that is already open is instant and never queued.
"""
import sys
import threading
import time

from .layout import DIRS

VISIT_MIN = 2.0     # a topic counts as visited when it stayed current this long (seconds)


class Launcher:
    """The current topic, the start queue and the notices about starts.

    map_state: state.MapState; terminal: terminal.Terminal;
    command_for(topic) -> (argv, env) of a topic tab; on_leave(topic id): the owner leaves a topic
    after a real visit; inst gives workdir and dwell.
    """

    def __init__(self, inst, map_state, terminal, command_for, on_leave):
        self.inst = inst
        self.map = map_state
        self.terminal = terminal
        self.command_for = command_for
        self.on_leave = on_leave
        self.cond = threading.Condition(threading.RLock())
        self.current = None              # the topic shown on the canvas
        self.current_since = time.time() # when `current` last changed
        self.last_active = None          # topic of the active terminal tab as last seen
        self.queue = []                  # topics waiting for their session to start
        self.launching = None            # topic whose session is starting right now
        self.notice = None               # last failure, shown until the next click
        self.ui = {'n': 0, 'at': 0.0, 'action': None}   # a request of the terminal to the page (new-topic form, ...)

    def log(self, msg):
        sys.stderr.write(time.strftime('%H:%M:%S ') + msg + '\n')
        sys.stderr.flush()

    def label(self, tid):
        t = self.map.topics().get(tid)
        return '"%s"' % (t['label'] if t else tid)

    def set_current(self, tid):
        """Call with the lock held. Leaving a topic after VISIT_MIN seconds ends a visit."""
        if tid == self.current:
            return
        if self.current in self.map.topics() and time.time() - self.current_since >= VISIT_MIN:
            self.on_leave(self.current)
        self.current = tid
        self.current_since = time.time()

    # ---------- switching ----------

    def focus(self, tid, source):
        if tid not in self.map.topics():
            return {'ok': False, 'message': 'No such topic: %s' % tid}
        with self.cond:
            tabs = self.terminal.tabs(fresh=True)
            self.notice = None
            if tabs is None:
                # the card can be read without the terminal: the current topic still moves
                self.set_current(tid)
                return {'ok': True, 'action': 'no_terminal', 'current': tid}
            existing = next((x for x in tabs if x['topic'] == tid), None)
            if existing:
                if not existing['active']:
                    ok, err = self.terminal.switch_to(existing)
                    if not ok:
                        return {'ok': False, 'message': 'The terminal did not switch to the session: %s' % err}
                self.last_active = tid
                action = 'switched'
            elif tid == self.launching:
                action = 'starting'
            elif tid in self.queue:
                action = 'queued'
            else:
                # topics queued earlier that the owner has already left are dropped
                del self.queue[:]
                self.queue.append(tid)
                self.cond.notify_all()
                action = 'queued'
            self.set_current(tid)
            self.log('%s %s (%s)' % (action, tid, source))
        if source == 'terminal':
            self.terminal.raise_window()
        return {'ok': True, 'action': action, 'current': tid}

    def sync(self, tabs):
        """Call with the lock held: follows a tab switched or closed in the terminal itself, and keeps
        the current topic on the map."""
        by_id = self.map.topics()
        if tabs:
            active = next((x for x in tabs if x['active']), None)
            a = active['topic'] if active and active['topic'] in by_id else None
            if a and a != self.last_active:
                self.set_current(a)
                self.last_active = a
        if self.current not in by_id:
            st = self.map.current()
            self.set_current(st['default'] if st['default'] in by_id else st['topics'][0]['id'])

    def move(self, direction, source):
        if direction not in DIRS:
            return {'ok': False, 'message': 'Unknown direction: %s' % direction}
        with self.cond:
            self.sync(self.terminal.tabs())
            cur = self.current
            nxt = self.map.neighbours().get(cur, {}).get(direction)
            if not nxt:
                return {'ok': False, 'current': cur, 'message': 'There are no topics in that direction.'}
            return self.focus(nxt, source)

    def request_ui(self, action):
        with self.cond:
            self.ui.update(n=self.ui['n'] + 1, at=time.time(), action=action)

    # ---------- starting sessions ----------

    def start_tab(self, tid):
        """Opens the topic's tab (call with the lock held). True if a session was started."""
        tabs = self.terminal.tabs(fresh=True)
        if tabs is None:
            self.notice = 'The map terminal is not running: did not open the session of %s.' % self.label(tid)
            return False
        t = self.map.topics().get(tid)
        if t is None or any(x['topic'] == tid for x in tabs):    # a topic deleted meanwhile has no session to start
            return False
        argv, env = self.command_for(t)
        # if the owner has moved on to another topic meanwhile, open the tab without switching to it
        background = tid != self.current
        ok, err = self.terminal.open_tab(tid, t['label'], t['name'], self.inst.workdir, env, argv, background)
        if not ok:
            self.notice = 'The terminal did not open the session of %s: %s' % (self.label(tid), err)
            self.log(self.notice)
            return False
        if not background:
            self.last_active = tid
        self.log('opened %s%s' % (tid, ' (in background)' if background else ''))
        return True

    def run(self):
        """Starts queued topic sessions one by one (the launcher thread)."""
        while True:
            with self.cond:
                while not self.queue:
                    self.cond.wait()
                tid = self.queue.pop(0)
                self.launching = tid
            # start only if the owner is still on this topic and has stayed there for dwell seconds
            skipped = False
            while True:
                with self.cond:
                    if self.current != tid:
                        self.launching = None
                        skipped = True
                        self.log('skipped %s: the owner moved on before its session started' % tid)
                        break
                    if time.time() - self.current_since >= self.inst.dwell:
                        break
                time.sleep(0.1)
            if skipped:
                continue
            with self.cond:
                self.start_tab(tid)
                self.launching = None

    def start_thread(self):
        th = threading.Thread(target=self.run, name='launcher', daemon=True)
        th.start()
        return th

    # ---------- what the canvas shows ----------

    def current_notice(self, tabs):
        if self.notice:
            return self.notice
        if tabs is None or self.current == self.launching or self.current in self.queue:
            return None
        if any(x['topic'] == self.current for x in tabs):
            return None
        return 'Topic %s has no open session. Click its dot to start it.' % self.label(self.current)
