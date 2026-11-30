"""What the Conversation tab of a topic's card shows: imported past messages, then the topic's own session.

Imported past messages are optional: data/past_messages.json in the home,

  {"topics": {topic id: [message, ...]},
   "sessions": {session key: {"short": "... {n}", "title": "... {n} ..."}}}

where a message is {"msg", "session", "num", "ts", "gist", "unsure", "own", "other", "user",
"asst", "summary"} exactly as the page gets it, and "sessions" optionally names the earlier
sessions the messages came from ({n} is replaced with the message number).
"""
import json
import sys
import threading
import time

from . import sessions
from .storage import file_sig

SUMMARY_GIST = 'Automatic summary of the earlier part of the conversation'
GIST_MAX = 140


def _log(msg):
    sys.stderr.write(time.strftime('%H:%M:%S ') + msg + '\n')
    sys.stderr.flush()


def load_past_messages(path):
    """({topic id: [messages]}, {session key: labels}); both empty when there is no file."""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}, {}
    except (OSError, ValueError) as e:
        _log('Past messages not loaded: %s' % e)
        return {}, {}
    if not isinstance(data, dict):
        _log('Past messages not loaded: %s does not hold a JSON object' % path)
        return {}, {}
    topics = data.get('topics') if isinstance(data.get('topics'), dict) else {}
    labels = data.get('sessions') if isinstance(data.get('sessions'), dict) else {}
    return topics, labels


def own_session_messages(turns):
    """The turns of the topic's own session as messages of the tab ("new 1", "new 2", ...). Turns an import
    wrote into the session are left out: the tab shows them among the imported messages already."""
    out = []
    for i, r in enumerate([r for r in turns if not r.get('imported')], 1):
        first = next((s.strip() for s in r['user'].split('\n') if s.strip()), '')
        if r['summary']:
            gist = SUMMARY_GIST
        else:
            gist = first if len(first) <= GIST_MAX else first[:GIST_MAX - 1] + '…'
        out.append({'msg': 'new%d' % i, 'session': 'new', 'num': i, 'ts': r['ts'], 'gist': gist,
                    'unsure': False, 'own': True, 'other': '', 'user': r['user'], 'asst': r['reply'],
                    'summary': r['summary']})
    return out


class TopicHistory:
    """Past messages of an instance and the own sessions of its topics, both re-read when their file changed
    (an import may add past messages while the server runs)."""

    def __init__(self, inst):
        self.inst = inst
        self._lock = threading.Lock()
        self._past_sig = None
        self._past = ({}, {})
        self._cache = {}

    def archive(self):
        """({topic id: [messages]}, {session key: labels}) of one and the same reading of the file."""
        sig = file_sig(self.inst.past_messages_path)
        with self._lock:
            if sig != self._past_sig:
                self._past = load_past_messages(self.inst.past_messages_path) if sig else ({}, {})
                self._past_sig = sig
            return self._past

    @property
    def past(self):
        return self.archive()[0]

    @property
    def session_labels(self):
        return self.archive()[1]

    def own(self, topic):
        path = sessions.session_path(self.inst.session_dir(), topic['session'])
        return own_session_messages(sessions.read_turns(path, self._cache))

    def count(self, topic):
        return len(self.past.get(topic['id'], [])) + len(self.own(topic))
