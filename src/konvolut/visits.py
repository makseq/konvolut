"""What is "new" for the owner in a topic: everything on its card (items and links) that
appeared or changed since the owner last left the topic.

data/visits.json: {topic id: {"at": ISO time of the last visit or null, "seen": [fingerprints],
"reply": when the agent had last finished an answer then (epoch seconds) or null}}.
A fingerprint is a short hash of an item's content (see cards.Card.finalize) or of a link.
Entries written by older versions have no "reply": read as null.
"""
import datetime
import json
import threading

from .cards import short_hash
from .storage import atomic_write


def link_fp(l):
    return 'l' + short_hash(l['from'], l['to'], l['mode'])


class Visits:
    """fingerprints(tid) -> set of what the topic holds now; topic(tid) -> topic dict or None;
    reply(tid) -> when the topic's agent last finished an answer (epoch seconds) or None."""

    def __init__(self, path, fingerprints, topic, reply):
        self.path = path
        self.fingerprints = fingerprints
        self.topic = topic
        self.reply = reply
        self.lock = threading.RLock()
        self.data = self._load()

    def _load(self):
        try:
            with open(self.path, encoding='utf-8') as f:
                v = json.load(f)
            return v if isinstance(v, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self):
        with self.lock:
            atomic_write(self.path, json.dumps(self.data, ensure_ascii=False))

    def baseline(self, tid):
        """What the owner had seen of this topic when he last left it. A topic made at runtime
        starts empty (all is new); any other topic starts with what it held when first seen."""
        with self.lock:
            v = self.data.get(tid)
            if v is None:
                t = self.topic(tid) or {}
                v = self.data[tid] = {'at': None, 'seen': [] if t.get('created') else sorted(self.fingerprints(tid)),
                                      'reply': self.reply(tid)}
                self.save()
            return v

    def seen(self, tid):
        return set(self.baseline(tid)['seen'])

    def reply_seen(self, tid):
        """When the agent had last finished an answer as the owner last left the topic, or None."""
        return self.baseline(tid).get('reply')

    def commit(self, tid):
        """The owner leaves the topic: what it holds now is seen."""
        with self.lock:
            self.data[tid] = {'at': datetime.datetime.now().isoformat(timespec='seconds'),
                              'seen': sorted(self.fingerprints(tid)), 'reply': self.reply(tid)}
            self.save()

    def mark_all_seen(self, tid):
        """A topic the owner has just made: nothing in it is new for him."""
        with self.lock:
            self.data[tid] = {'at': None, 'seen': sorted(self.fingerprints(tid)), 'reply': self.reply(tid)}
            self.save()

    def owner_change(self, tids, fn):
        """Runs fn(); what it adds to these topics is the owner's own change, not "new" for him."""
        tids = [t for t in tids if t]
        before = {t: self.fingerprints(t) for t in tids if self.topic(t)}
        res = fn()
        with self.lock:
            for tid in tids:
                if not self.topic(tid):
                    continue
                v = self.baseline(tid)
                add = self.fingerprints(tid) - before.get(tid, set())
                if add:
                    v['seen'] = sorted(set(v['seen']) | add)
            self.save()
        return res
