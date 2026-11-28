"""What the reading panel shows for a topic: imported past messages, then the topic's own session.

Imported past messages are optional: data/past_messages.json in the home,

  {"topics": {topic id: [message, ...]},
   "sessions": {session key: {"short": "... {n}", "title": "... {n} ..."}}}

where a message is {"msg", "session", "num", "ts", "gist", "unsure", "own", "other", "user",
"asst", "summary"} exactly as the panel gets it, and "sessions" optionally names the earlier
sessions the messages came from ({n} is replaced with the message number).
"""
import json
import sys
import time

from . import sessions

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
    """The turns of the topic's own session as panel messages ("new 1", "new 2", ...)."""
    out = []
    for i, r in enumerate(turns, 1):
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
    """Past messages of an instance (read once) and the own sessions of its topics (re-read on change)."""

    def __init__(self, inst):
        self.inst = inst
        self.past, self.session_labels = load_past_messages(inst.past_messages_path)
        self._cache = {}

    def own(self, topic):
        path = sessions.session_path(self.inst.session_dir(), topic['session'])
        return own_session_messages(sessions.read_turns(path, self._cache))

    def count(self, topic):
        return len(self.past.get(topic['id'], [])) + len(self.own(topic))
