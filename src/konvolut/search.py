"""Keyword search over the messages of a map's Conversation tabs (server.py, GET /api/search; the page's
SearchDialog). Plain functions over messages as history.py gives them, no I/O and no index: all the text of
a map is a few megabytes, and its session files are parsed only when they change (sessions.read_turns), so a
scan per request is fast enough.

A query is its words of two or more characters, lowercased (a single letter is in nearly every message, so it is
left out: it is not required, not marked and does not place the snippet); a message is found when every word
occurs in the owner's question (never in an automatic summary, which the program wrote), or, when asked for, in
the agent's answer: anywhere, in any order and letter case, also inside a longer word. A query without such a word
is not searched.
"""
import re

QUERY_MAX = 200            # characters of a query that are searched
BEFORE, AFTER = 60, 140    # characters of a snippet before and after the first word found
LIMIT = 100                # hits returned, the newest first
DATED = re.compile(r'\d{4}-\d\d-\d\d')


def words(q):
    """The words of a query: trimmed, at most QUERY_MAX characters, split on whitespace, lowercased, the words of
    one character left out."""
    return [w for w in (q or '').strip()[:QUERY_MAX].lower().split() if len(w) >= 2]


def matches(text, ws):
    """Every word occurs in the text, in any order and letter case."""
    low = (text or '').lower()
    return all(w in low for w in ws)


def snippet(text, ws):
    """The part of the text round the first occurrence of any word (the start of the text when none is found),
    on one line, with an ellipsis where it is cut."""
    text = text or ''
    m = re.search('|'.join(re.escape(w) for w in ws), text, re.IGNORECASE) if ws else None
    at = m.start() if m else 0
    start, end = max(0, at - BEFORE), min(len(text), at + AFTER)
    return ('…' if start else '') + ' '.join(text[start:end].split()) + ('…' if end < len(text) else '')


def find(sources, ws, answers, limit=LIMIT):
    """(the first `limit` hits, number of all hits, number of topics with a hit). sources: [(topic id, message)].
    A hit names its message and the part that matched, 'user' (the question, when both did) or 'asst'; the
    newest come first (messages without a time last, equal times in the order of the sources)."""
    found = []
    for tid, m in sources:
        if not m.get('summary') and matches(m.get('user'), ws):
            found.append((tid, m, 'user'))
        elif answers and matches(m.get('asst'), ws):
            found.append((tid, m, 'asst'))

    def when(f):
        ts = f[1].get('ts') or ''
        return ts if isinstance(ts, str) and DATED.match(ts) else ''
    found.sort(key=when, reverse=True)       # stable: equal times keep their order
    hits = [{'topic': tid, 'msg': m.get('msg'), 'session': m.get('session'), 'num': m.get('num'), 'ts': m.get('ts'),
             'part': part, 'snippet': snippet(m.get(part), ws)} for tid, m, part in found[:limit]]
    return hits, len(found), len({f[0] for f in found})
