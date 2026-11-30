"""Bringing an old Claude Code session into a map: konvolut migrate extract | check | apply | install-skill.

The work is split in two. The part that needs no judgement is here: `extract` turns a session file
into one record per owner turn and readable chunks; `check` validates a plan against those turns
and the map and shows what would change; `apply` writes the plan into the map. Reading the chunks
and writing the plan is done by Claude, following .claude/skills/konvolut-migrate/SKILL.md.

The work folder DIR (by default <home>/migrate/<session id>):

  index.json     the source file, the number of turns, the time range, the list of chunks
  turns.jsonl    one owner turn per line: {"n", "uuid", "ts", "user", "reply", "summary", "images",
                 "queued", "hash"}; "uuid" identifies the user entry that started the turn, "hash"
                 its text (both stay the same when the session grows)
  chunks/NNN.md  the turns as readable text, at most CHUNK_CHARS characters each; a turn is never
                 split, an oversized one is cut in the chunk (it stays whole in turns.jsonl)
  notes.md       running notes of whoever reads the chunks (the program never touches it)
  plan.json      the plan, written by the reader:

  {"session_label": "short name of the old conversation"            (optional),
   "default": "topic id"                                            (optional, for a new map),
   "families": {"family id": "label"},
   "topics": [{"id", "existing": true|false,
               "label", "name", "family", "about"                   (a new topic: all but about needed),
               "conclusions": [{"date": "YYYY-MM-DD", "text"}],
               "debts": [{"text", "status": "open|done|dropped|deferred", "date"?, "until"?}]}],
   "links": [{"from", "to", "mode": "conclusions_only|full_history|occasional_reference"}],
   "assignments": [{"n", "uuid", "topic", "second"?, "gist"?, "unsure"?}]}

  A deferred debt needs "until"; a debt without "date" gets the date of the import. "uuid" of an
  assignment is the turn's uuid or its first 8 characters or more.

What an import has done is recorded in <home>/data/migrations.json, per source session: the topics it
created, the conclusions, debts and links it added (so they are never added again, even after the
owner edited or closed them), the transcripts it owns (with a fingerprint of what it wrote: a file
edited since keeps the edit, only the import's own part in it is replaced, and only while that part is
as the import wrote it; a part changed by hand is left alone and apply says so), the topic sessions it
seeded (with a fingerprint: a session the owner has continued is never written again) and the turns it
imported (an import of the grown session continues only when these turns are still the same). The
record is saved after each step that writes (the map, each card, each transcript, each seeded
session), so an apply cut short is continued by the next one without adding anything twice. A
transcript saved by someone else while apply runs is not written ("changed during apply").

Seeded sessions: apply also writes the imported messages of a topic into the topic's own Claude Code
session, when that session does not exist yet, so that opening the topic resumes them (the newest
messages up to SESSION_CHARS characters, between one opening note and one closing marker, under the
topic's name; the file format is in sessions.py). A topic that already has a session keeps it
untouched; its imported messages are in the card's Conversation tab and the transcript only.
"""
import datetime
import glob
import hashlib
import json
import os
import re
import shlex
import shutil

from . import cards, claude, history, sessions
from .config import Instance, executable, write_default_config
from .errors import KonvolutError
from .state import MODE_ARGS, MODES, MapState, add_named_topic, topics_by_id
from .storage import WriteLock, atomic_write, create_new, file_sig, read_text

CHUNK_CHARS = 60000
SESSION_CHARS = 400000          # text of imported messages written into one topic session, at most
NO_ANSWER = '(No answer was recorded for this message.)'
SUMMARY_NOTE = '[Automatic summary Claude Code wrote when that conversation was compacted, not the owner\'s words]'
CLOSING_NOTE = '[Konvolut: the imported messages end here; what follows is new work in this topic.]'
ID_RE = re.compile(r'[a-z][a-z0-9_]{0,31}')
DEBT_STATUSES = ('open', 'done', 'dropped', 'deferred')
LABEL_MAX, NAME_MAX = 40, 200
SKILL_NAME = 'konvolut-migrate'
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SKILL_DIR = os.path.join(REPO, '.claude', 'skills', SKILL_NAME)
SKILL_PATH_LINE = re.compile(r'^Command path: .*$', re.M)
SECTION_RE = re.compile(r'<!-- konvolut-import begin (\S+) -->\n.*?<!-- konvolut-import end \1 -->\n?', re.S)


def _h(*parts):
    return hashlib.sha1('\x1f'.join(str(p) for p in parts).encode('utf-8')).hexdigest()[:16]


def _norm(text):
    return cards.one_line(text).casefold()


def _when(ts):
    return (ts or '')[:16].replace('T', ' ')


def _read_json(path, what, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        if default is not None:
            return default
        raise KonvolutError('There is no %s: %s' % (what, path))
    except (OSError, ValueError) as e:
        raise KonvolutError('Cannot read the %s %s: %s' % (what, path, e))
    if not isinstance(data, dict):
        raise KonvolutError('The %s %s must hold a JSON object.' % (what, path))
    return data


def _dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1) + '\n'


def _write_if_changed(path, text):
    if read_text(path) == text and os.path.exists(path):
        return False
    atomic_write(path, text)
    return True


# ---------- extract ----------

def find_session(inst, arg):
    """The session file: a path, or a session id looked up in the Claude Code projects folder."""
    if os.path.isfile(arg):
        return os.path.abspath(arg)
    sid = arg[:-6] if arg.endswith('.jsonl') else arg
    if not re.fullmatch(r'[A-Za-z0-9_-]+', sid):
        raise KonvolutError('No such session file: %s' % arg)
    hits = sorted(glob.glob(os.path.join(glob.escape(inst.claude_projects_dir), '*', sid + '.jsonl')))
    if not hits:
        raise KonvolutError('No session %s in %s. Give the path of its .jsonl file instead.'
                            % (sid, inst.claude_projects_dir))
    if len(hits) > 1:
        raise KonvolutError('The session id %s is in several project folders; give the path of the file:\n  %s'
                            % (sid, '\n  '.join(hits)))
    return hits[0]


def _noting_cwd(lines, found, folder):
    """The lines as they are. Into `found`: "cwd", the first working directory in them, and "project_cwd",
    the first one whose Claude Code folder name is `folder` (the folder the session file lies in, named
    after the folder the session was started in; the first one may be a subfolder it moved to)."""
    for line in lines:
        if not found['project_cwd'] and '"cwd"' in line:
            try:
                c = json.loads(line).get('cwd')
            except (ValueError, AttributeError):
                c = None
            if isinstance(c, str) and c:
                found['cwd'] = found['cwd'] or c
                if sessions.folder_name(c) == folder:
                    found['project_cwd'] = c
        yield line


def _cut(text, n, num, what):
    if len(text) <= n:
        return text
    return (text[:max(0, n)].rstrip() + '\n[... cut here: %d more characters of the %s; the whole turn %d is in '
            'turns.jsonl]' % (len(text) - max(0, n), what, num))


def render_turn(r, limit=CHUNK_CHARS):
    """A turn as readable text for a chunk, at most `limit` characters."""
    head = ['## Turn %d · %s · id %s' % (r['n'], _when(r['ts']) or '(no time)', (r['uuid'] or '-')[:8]), '']
    if r['summary']:
        head += ['(An automatic summary Claude Code wrote when the conversation was compacted: not the owner\'s '
                 'words.)', '']
    if r['images']:
        head += ['(%d image(s) attached; they are not in this text.)' % r['images'], '']
    who = '### Automatic summary' if r['summary'] else '### Owner'
    user, reply = r['user'], r['reply'] or '(nothing recorded)'
    skel = len('\n'.join(head + [who, '', '', '', '### Agent', '', '', ''])) + 2 * 120

    def build(u, a):
        return '\n'.join(head + [who, '', u, '', '### Agent', '', a, '']) + '\n'
    text = build(user, reply)
    if len(text) <= limit:
        return text
    budget = max(0, limit - skel)
    keep_u = min(len(user), max(budget // 2, budget - len(reply)))
    return build(_cut(user, keep_u, r['n'], 'owner\'s message'), _cut(reply, budget - keep_u, r['n'], 'answer'))


def extract(inst, arg, out=None, chunk_chars=CHUNK_CHARS):
    """Writes turns.jsonl, chunks/ and index.json into the work folder; returns (folder, index)."""
    src = find_session(inst, arg)
    sid = os.path.splitext(os.path.basename(src))[0]
    out = os.path.abspath(os.path.expanduser(out or os.path.join(inst.home, 'migrate', sid)))
    chunk_dir = os.path.join(out, 'chunks')
    os.makedirs(chunk_dir, exist_ok=True)
    st = os.stat(src)
    turns_path = os.path.join(out, 'turns.jsonl')
    tmp = turns_path + '.part'
    chunks, buf, cwd = [], [], {'cwd': '', 'project_cwd': ''}
    size = [0]
    count = summaries = 0
    first_ts = last_ts = ''

    def flush():
        if not buf:
            return
        name = 'chunks/%03d.md' % (len(chunks) + 1)
        a, b = buf[0][0], buf[-1][0]
        text = '# Chunk %d: turns %d to %d\n\n' % (len(chunks) + 1, a['n'], b['n']) + '\n'.join(x[1] for x in buf)
        atomic_write(os.path.join(out, name), text)
        chunks.append({'file': name, 'first': a['n'], 'last': b['n'], 'chars': len(text),
                       'from': a['ts'], 'to': b['ts']})
        del buf[:]
        size[0] = 0

    with open(src, encoding='utf-8', errors='replace') as f, open(tmp, 'w', encoding='utf-8') as tf:
        for t in sessions.iter_turns(_noting_cwd(f, cwd, os.path.basename(os.path.dirname(src)))):
            count += 1
            r = {'n': count, 'uuid': t['uuid'], 'ts': t['ts'], 'user': t['user'], 'reply': t['reply'],
                 'summary': t['summary'], 'images': t['images'], 'queued': t['queued'],
                 'hash': _h(t['uuid'], t['base'])}
            tf.write(json.dumps(r, ensure_ascii=False) + '\n')
            summaries += r['summary']
            first_ts = first_ts or r['ts']
            last_ts = r['ts'] or last_ts
            piece = render_turn(r, chunk_chars - 200)
            if buf and size[0] + len(piece) + 200 > chunk_chars:
                flush()
            buf.append((r, piece))
            size[0] += len(piece) + 1
        flush()
    os.replace(tmp, turns_path)
    names = {os.path.basename(c['file']) for c in chunks}
    for p in glob.glob(os.path.join(chunk_dir, '*.md')):
        if os.path.basename(p) not in names:
            os.remove(p)        # a chunk of an earlier extraction that has no counterpart now
    index = {'source': {'path': src, 'session_id': sid, 'size': st.st_size,
                        'mtime': datetime.datetime.fromtimestamp(st.st_mtime).isoformat(timespec='seconds'),
                        'cwd': cwd['cwd'], 'project_cwd': cwd['project_cwd']},
             'extracted_at': datetime.datetime.now().isoformat(timespec='seconds'),
             'turns': count, 'summaries': summaries, 'first_ts': first_ts, 'last_ts': last_ts,
             'chunk_chars': chunk_chars, 'turns_file': 'turns.jsonl', 'plan_file': 'plan.json', 'chunks': chunks}
    atomic_write(os.path.join(out, 'index.json'), _dump(index))
    return out, index


def map_command(inst, args):
    """A konvolut command to print that names this map, so that it means the same map from any folder and in a
    topic session (whose $KONVOLUT_HOME is its own map): --project for a map found from a project folder (given
    with --project or the current folder), else --home with the map's folder."""
    where = ['--project', inst.project] if inst.project else ['--home', inst.home]
    return shlex.join(['konvolut'] + where + list(args))


def extract_text(inst, out, index):
    return ('Extracted %d turns of session %s (%s to %s, %d automatic summaries) into %s: %d chunks of at most %d '
            'characters (chunks/), one record per turn (turns.jsonl) and index.json.\nNext: read the chunks one at '
            'a time, write plan.json in that folder, then run: %s'
            % (index['turns'], index['source']['session_id'], _when(index['first_ts']), _when(index['last_ts']),
               index['summaries'], out, len(index['chunks']), index['chunk_chars'],
               map_command(inst, ['migrate', 'check', out])))


# ---------- reading a work folder ----------

def load_work(d):
    d = os.path.abspath(os.path.expanduser(d))
    index = _read_json(os.path.join(d, 'index.json'), 'index of the extraction (run konvolut migrate extract first)')
    turns = []
    try:
        with open(os.path.join(d, 'turns.jsonl'), encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    turns.append(json.loads(line))
    except (OSError, ValueError) as e:
        raise KonvolutError('Cannot read the turns of the extraction in %s: %s' % (d, e))
    if len(turns) != index.get('turns') or [t.get('n') for t in turns] != list(range(1, len(turns) + 1)):
        raise KonvolutError('turns.jsonl in %s does not match index.json: extract the session again.' % d)
    plan = _read_json(os.path.join(d, 'plan.json'), 'plan')
    return d, index, turns, plan


def session_key(sid):
    return 'imp_' + re.sub(r'[^A-Za-z0-9]', '', sid)[:8].lower()


def migrations_path(inst):
    return os.path.join(inst.data_dir, 'migrations.json')


def load_migrations(inst):
    data = _read_json(migrations_path(inst), 'record of imports', default={'sessions': {}})
    if not isinstance(data.get('sessions'), dict):
        raise KonvolutError('%s: "sessions" must be a JSON object.' % migrations_path(inst))
    return data


def load_map(inst):
    """The state dict, or an empty map when the home has none yet."""
    if os.path.exists(inst.state_path):
        return MapState(inst).load(), True
    return {'default': None, 'canvas': {'width': 880, 'height': 760}, 'families': {}, 'topics': [],
            'links': []}, False


def topic_session_path(session_dir, session_id):
    """The session file of a topic, or None when its session id is not a plain file name that stays inside
    session_dir (empty, absolute, with a path separator or "..")."""
    if (not isinstance(session_id, str) or not session_id or os.path.isabs(session_id) or '..' in session_id
            or any(c in session_id for c in (os.sep, os.altsep) if c)):
        return None
    path = sessions.session_path(session_dir, session_id)
    return path if os.path.dirname(os.path.abspath(path)) == os.path.abspath(session_dir) else None


# ---------- check ----------

def _item_key(kind, text):
    return kind[0] + _h(_norm(text))


def _date_ok(s):
    return isinstance(s, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', s) and cards.parse_date(s) is not None


def _text(s, n=None):
    s = cards.one_line(s) if isinstance(s, str) else ''
    return s if (n is None or len(s) <= n) else None


def validate(inst, index, turns, plan, st, has_map, migrations):
    """Everything check and apply need: (errors, context). Nothing is written."""
    E = []
    sid = str((index.get('source') or {}).get('session_id') or '')
    key = session_key(sid)
    recs = migrations['sessions']
    rec = recs.get(sid) or {}
    for other_sid, r in recs.items():
        if other_sid != sid and r.get('key') == key:
            E.append('Another imported session (%s) already uses the archive key %s.' % (other_sid, key))
    by_id = topics_by_id(st)
    created_before = set(rec.get('created') or [])
    families = dict(st.get('families') or {})
    plan_families = plan.get('families') or {}
    if not isinstance(plan_families, dict):
        E.append('"families" must be an object {family id: label}.')
        plan_families = {}
    new_families = {}
    for fid, flabel in plan_families.items():
        if not ID_RE.fullmatch(str(fid)):
            E.append('Family id "%s": use lowercase Latin letters, digits and "_", starting with a letter.' % fid)
        elif not _text(flabel, LABEL_MAX):
            E.append('Family "%s" needs a label of at most %d characters.' % (fid, LABEL_MAX))
        elif fid not in families:
            new_families[fid] = _text(flabel)

    # topics
    topics, seen = [], set()
    raw_topics = plan.get('topics')
    if not isinstance(raw_topics, list) or not raw_topics:
        E.append('"topics" must be a non-empty list.')
        raw_topics = []
    for i, t in enumerate(raw_topics, 1):
        if not isinstance(t, dict):
            E.append('Topic %d is not an object.' % i)
            continue
        tid = t.get('id')
        where = 'Topic "%s"' % tid
        if not isinstance(tid, str) or not ID_RE.fullmatch(tid):
            E.append('Topic %d: the id "%s" is not valid: lowercase Latin letters, digits and "_", starting with a '
                     'letter, at most 32 characters.' % (i, tid))
            continue
        if tid in seen:
            E.append('%s is in the plan twice.' % where)
            continue
        seen.add(tid)
        existing = t.get('existing')
        if not isinstance(existing, bool):
            E.append('%s: "existing" must be true or false.' % where)
            continue
        about = t.get('about')
        spec = {'id': tid, 'existing': existing, 'about': about.strip() if isinstance(about, str) else ''}
        if existing:
            if tid not in by_id:
                E.append('%s is marked existing but is not on the map.' % where)
                continue
            o = by_id[tid]
            spec.update(label=o['label'], name=o['name'], family=o['family'], status='existing')
        else:
            label, name, fam = _text(t.get('label'), LABEL_MAX), _text(t.get('name'), NAME_MAX), t.get('family')
            if not label:
                E.append('%s needs a "label" of at most %d characters (the name under its point).' % (where, LABEL_MAX))
            if not name:
                E.append('%s needs a "name" of at most %d characters.' % (where, NAME_MAX))
            if not isinstance(fam, str) or (fam not in families and fam not in new_families):
                E.append('%s: the family "%s" is neither on the map nor in "families" of the plan.' % (where, fam))
            if tid in by_id:
                if tid in created_before:
                    status = 'created_before'
                else:
                    E.append('%s is new in the plan, but the map already has a topic with this id (%s): mark it '
                             '"existing": true to add to it, or choose another id.' % (where, by_id[tid]['label']))
                    continue
            elif os.path.exists(inst.card_path(tid)) and tid not in created_before:
                E.append('%s is new in the plan, but there is a card file %s that belongs to no topic on the map: '
                         'choose another id or move the file away.' % (where, inst.card_path(tid)))
                continue
            else:
                status = 'recreate' if tid in created_before else 'new'
            if tid in by_id:
                o = by_id[tid]
                spec.update(label=o['label'], name=o['name'], family=o['family'], status=status)
            else:
                spec.update(label=label, name=name, family=fam, status=status)
        if tid in by_id and not topic_session_path(inst.session_dir(), by_id[tid].get('session')):
            E.append('%s: its session id on the map ("%s") is empty or not a plain file name inside the session '
                     'folder %s; correct it in %s.' % (where, by_id[tid].get('session'), inst.session_dir(),
                                                       inst.state_path))
        # conclusions and debts
        spec['conclusions'], spec['debts'] = [], []
        norms = set()
        for kind in ('conclusions', 'debts'):
            items = t.get(kind) or []
            if not isinstance(items, list):
                E.append('%s: "%s" must be a list.' % (where, kind))
                continue
            for j, it in enumerate(items, 1):
                what = '%s, %s %d' % (where, kind[:-1], j)
                if not isinstance(it, dict) or not _text(it.get('text')):
                    E.append('%s: needs a "text".' % what)
                    continue
                text = _text(it['text'])
                if (kind, _norm(text)) in norms:
                    E.append('%s: the same text is in the plan twice.' % what)
                    continue
                norms.add((kind, _norm(text)))
                if kind == 'conclusions':
                    if not _date_ok(it.get('date')):
                        E.append('%s: "date" must be YYYY-MM-DD.' % what)
                        continue
                    spec['conclusions'].append({'date': it['date'], 'text': text, 'key': _item_key(kind, text)})
                    continue
                status, until, date = it.get('status', 'open'), it.get('until'), it.get('date')
                if status not in DEBT_STATUSES:
                    E.append('%s: "status" must be one of %s.' % (what, ', '.join(DEBT_STATUSES)))
                    continue
                if status == 'deferred' and not _date_ok(until):
                    E.append('%s: a deferred debt needs "until" as YYYY-MM-DD.' % what)
                    continue
                if status != 'deferred' and until not in (None, ''):
                    E.append('%s: only a deferred debt has "until".' % what)
                    continue
                if date not in (None, '') and not _date_ok(date):
                    E.append('%s: "date" must be YYYY-MM-DD.' % what)
                    continue
                spec['debts'].append({'text': text, 'status': status, 'until': until or '', 'date': date or '',
                                      'key': _item_key(kind, text)})
        topics.append(spec)
    plan_ids = {t['id'] for t in topics}
    known = plan_ids | set(by_id)

    # links
    links_add, links_kept, links_gone, pairs = [], [], [], set()
    map_pairs = {(l['from'], l['to']): l['mode'] for l in st['links']}
    rec_links = {tuple(x) for x in rec.get('links') or []}
    raw_links = plan.get('links') or []
    if not isinstance(raw_links, list):
        E.append('"links" must be a list.')
        raw_links = []
    for i, l in enumerate(raw_links, 1):
        if not isinstance(l, dict):
            E.append('Link %d is not an object.' % i)
            continue
        a, b, mode = l.get('from'), l.get('to'), l.get('mode')
        mode = MODE_ARGS.get(mode, mode) if isinstance(mode, str) else mode
        if a not in known or b not in known:
            E.append('Link %d (%s -> %s): both ends must be topics of the plan or of the map.' % (i, a, b))
            continue
        if a == b:
            E.append('Link %d: a topic cannot look at itself (%s).' % (i, a))
            continue
        if mode not in MODES:
            E.append('Link %d (%s -> %s): the mode must be one of %s.' % (i, a, b, ', '.join(MODES)))
            continue
        if (a, b) in pairs:
            E.append('Link %s -> %s is in the plan twice.' % (a, b))
            continue
        pairs.add((a, b))
        item = {'from': a, 'to': b, 'mode': mode}
        if (a, b) in map_pairs:
            links_kept.append(dict(item, mode_on_map=map_pairs[(a, b)]))
        elif (a, b) in rec_links:
            links_gone.append(item)      # added by an earlier import and removed since: not added again
        else:
            links_add.append(item)

    # assignments: every turn exactly once
    assign = {}
    raw_as = plan.get('assignments')
    if not isinstance(raw_as, list):
        E.append('"assignments" must be a list.')
        raw_as = []
    by_n = {t['n']: t for t in turns}
    dup, unknown = [], []
    for i, a in enumerate(raw_as, 1):
        if not isinstance(a, dict) or not isinstance(a.get('n'), int) or isinstance(a.get('n'), bool):
            E.append('Assignment %d needs a turn number "n".' % i)
            continue
        n = a['n']
        if n not in by_n:
            unknown.append(n)
            continue
        if n in assign:
            dup.append(n)
            continue
        turn = by_n[n]
        u = a.get('uuid') or ''
        if turn['uuid'] and not (u == turn['uuid'] or (isinstance(u, str) and len(u) >= 8
                                                       and turn['uuid'].startswith(u))):
            E.append('Turn %d: "uuid" must be the id of the turn (%s, or its first 8 characters): the plan may '
                     'belong to another extraction.' % (n, turn['uuid']))
            continue
        if not turn['uuid'] and u:
            E.append('Turn %d has no id in the session file; leave "uuid" out.' % n)
            continue
        main, second = a.get('topic'), a.get('second') or ''
        if main not in plan_ids:
            E.append('Turn %d: the topic "%s" is not in "topics" of the plan.' % (n, main))
            continue
        if second and (second not in plan_ids or second == main):
            E.append('Turn %d: "second" must be another topic of the plan.' % n)
            continue
        gist = _text(a.get('gist')) or ''
        assign[n] = {'topic': main, 'second': second, 'gist': gist, 'unsure': bool(a.get('unsure'))}
    if unknown:
        E.append('Assignments for turns that do not exist: %s.' % _nums(unknown))
    if dup:
        E.append('Turns assigned more than once: %s.' % _nums(dup))
    missing = [t['n'] for t in turns if t['n'] not in assign]
    if missing:
        E.append('Turns without an assignment: %s.' % _nums(missing))
    default = plan.get('default')
    if default not in (None, '') and default not in plan_ids:
        E.append('"default" must be a topic of the plan.')

    # an earlier import of this session: its turns must still be the same
    old = rec.get('turns') or []
    if len(old) > len(turns):
        E.append('This session was imported before with %d turns, the extraction has only %d: is it the same '
                 'session file? Nothing can be applied.' % (len(old), len(turns)))
    else:
        changed = [o['n'] for o, t in zip(old, turns) if o.get('uuid') != t['uuid'] or o.get('hash') != t['hash']]
        if changed:
            E.append('The earlier part of this session has changed since it was imported (turns %s are not the '
                     'same: rewound, edited, or another file with the same id). The import cannot continue on top '
                     'of the earlier one.' % _nums(changed))
    grown = bool(old) and len(old) <= len(turns) and old[-1].get('reply') != _h(turns[len(old) - 1]['reply'])

    # files that must be readable before anything is written
    past = None
    try:
        past = _read_json(inst.past_messages_path, 'archive of past messages', default={})
    except KonvolutError as e:
        E.append('%s; it would not be overwritten.' % e)
    ctx = {'sid': sid, 'key': key, 'rec': rec, 'st': st, 'has_map': has_map, 'by_id': by_id, 'topics': topics,
           'new_families': new_families, 'links_add': links_add, 'links_kept': links_kept, 'links_gone': links_gone,
           'assign': assign, 'turns': turns, 'index': index, 'old_turns': len(old), 'grown': grown, 'past': past,
           'label': _text(plan.get('session_label'), LABEL_MAX) or 'old ' + sid[:8],
           'default': default or (topics[0]['id'] if topics else None)}
    if plan.get('session_label') not in (None, '') and not _text(plan.get('session_label'), LABEL_MAX):
        E.append('"session_label" must be one line of at most %d characters.' % LABEL_MAX)
    return E, ctx


def _nums(ns):
    ns = sorted(set(ns))
    out, i = [], 0
    while i < len(ns):
        j = i
        while j + 1 < len(ns) and ns[j + 1] == ns[j] + 1:
            j += 1
        out.append(str(ns[i]) if i == j else '%d-%d' % (ns[i], ns[j]))
        i = j + 1
    return ', '.join(out[:40]) + (' ...' if len(out) > 40 else '')


# ---------- what an apply would write ----------

def card_plan(inst, ctx, spec):
    """(conclusions to add, debts to add, applied before, already in the card) for one topic."""
    applied = set((ctx['rec'].get('items') or {}).get(spec['id']) or [])
    card = cards.load_card(inst, spec['id']) if spec['status'] != 'new' else None
    have = {k: {_norm(it['text']) for it in (card.items(k) if card else [])} for k in ('conclusions', 'debts')}
    add = {'conclusions': [], 'debts': []}
    before = present = 0
    for k in ('conclusions', 'debts'):
        for it in spec[k]:
            if it['key'] in applied:
                before += 1
            elif _norm(it['text']) in have[k]:
                present += 1
            else:
                add[k].append(it)
    return add['conclusions'], add['debts'], before, present


def messages(ctx):
    """{topic id: [messages of this import, as the card's Conversation tab shows them]}."""
    key, out = ctx['key'], {}
    for t in ctx['turns']:
        a = ctx['assign'].get(t['n'])
        if not a:
            continue
        if a['gist']:
            gist = a['gist']
        elif t['summary']:
            gist = history.SUMMARY_GIST
        else:
            gist = next((s.strip() for s in t['user'].split('\n') if s.strip()), '')
        if len(gist) > history.GIST_MAX:
            gist = gist[:history.GIST_MAX - 1] + cards.ELLIPSIS
        for tid in [a['topic']] + ([a['second']] if a['second'] else []):
            own = tid == a['topic']
            out.setdefault(tid, []).append({
                'msg': '%s%d' % (key, t['n']), 'session': key, 'num': t['n'], 'ts': t['ts'], 'gist': gist,
                'unsure': a['unsure'], 'own': own, 'other': a['second'] if own else a['topic'],
                'user': t['user'], 'asst': t['reply'], 'summary': t['summary']})
    return out


def _safe(text):
    return (text or '').replace('<!-- konvolut-import', '<!-- konvolut import')


def transcript_section(ctx, tid, msgs):
    """This import's part of history/<tid>.md, between its begin and end markers."""
    label, labels = ctx['label'], {t['id']: t['label'] for t in ctx['topics']}
    own = sum(1 for m in msgs if m['own'])
    L = ['<!-- konvolut-import begin %s -->' % ctx['key'],
         '## Earlier conversation "%s" (Claude Code session %s)' % (label, ctx['sid']), '',
         'Messages of that conversation that belong to this topic, oldest first: %d whose main topic is this one '
         'and %d whose main topic is another one but which also concern this topic (marked "main topic: ..."). The '
         'sorting into topics was made by an AI and can be wrong; uncertain cases are marked. "%s #12" is the 12th '
         'message of the owner in that conversation, the same number as in the Conversation tab of the topic\'s '
         'card on the map. The answer is the final text of the agent after its last tool call; when the agent '
         'reported again later, after background work had finished, that text follows under "[later HH:MM]". Tool '
         'calls and intermediate steps are left out. Messages the owner sent while the agent was working are added '
         'to the message they arrived with, marked "[sent while the agent was working, HH:MM]". Taken from the '
         'session file as it was on %s; later messages of that conversation are not here.'
         % (own, len(msgs) - own, label, _when(ctx['index'].get('extracted_at'))), '', '### Index', '']
    for m in msgs:
        mark = '' if m['own'] else ' (main topic: "%s" (%s))' % (labels.get(m['other'], m['other']), m['other'])
        L.append('- %s #%d · %s · %s%s%s' % (label, m['num'], _when(m['ts']), m['gist'], mark,
                                             '; topic uncertain' if m['unsure'] else ''))
    for m in msgs:
        L += ['', '---', '', '### %s #%d · %s' % (label, m['num'], _when(m['ts'])), '', 'Gist: ' + m['gist']]
        if m['own']:
            where = 'Topic: this one' + ('; also concerns "%s" (%s)' % (labels.get(m['other'], m['other']), m['other'])
                                         if m['other'] else '')
        else:
            where = ('Main topic: "%s" (%s); included here because it also concerns this topic'
                     % (labels.get(m['other'], m['other']), m['other']))
        L += [where + ('; topic uncertain' if m['unsure'] else '') + '.', '']
        if m['summary']:
            L += ['#### Automatic summary (written by Claude Code when the conversation was compacted, not the '
                  'owner\'s words)', '', _safe(m['user']), '']
        else:
            L += ['#### Owner', '', _safe(m['user']), '']
        L += ['#### Agent\'s answer', '', _safe(m['asst']) or '(nothing recorded)']
    L.append('<!-- konvolut-import end %s -->' % ctx['key'])
    return '\n'.join(L) + '\n'


def transcript_header(spec):
    return ('# Conversation of topic "%s" (%s)\n\nEarlier conversations brought into this topic with konvolut '
            'migrate. Each part below holds the messages of one earlier Claude Code session that belong to this '
            'topic.\n\n' % (spec['label'], spec['id']))


def transcript_text(ctx, spec, old, owned, section):
    """The new text of history/<id>.md, or None when the file should go away. A file this import owns
    is written anew (other imports' parts in it are kept); any other file is kept as it is and only
    this import's part in it is appended or replaced."""
    key = ctx['key']
    others = [m.group(0) for m in SECTION_RE.finditer(old) if m.group(1) != key]
    if owned or not old:
        parts = ([section] if section else []) + [o.rstrip('\n') + '\n' for o in others]
        return transcript_header(spec) + '\n'.join(parts) if parts else None
    mine = [m for m in SECTION_RE.finditer(old) if m.group(1) == key]
    if mine:
        m = mine[0]
        return old[:m.start()] + (section or '') + old[m.end():]
    if not section:
        return old
    return old.rstrip('\n') + '\n\n' + section


def transcript_plan(inst, ctx, msgs):
    """[(spec, path, new text or None, what happens, 'owned', 'section' or 'edited', signature of the file
    before it was read, fingerprint of this import's part)] for the topics this import has or had messages in;
    'owned': the whole file is this import's (it made the file and nobody changed it since); 'edited': this
    import's part in the file is no longer as the import wrote it (changed by hand), the file is left alone."""
    owned = ctx['rec'].get('transcripts') or {}
    written = ctx['rec'].get('transcript_hashes') or {}
    parts = ctx['rec'].get('section_hashes') or {}
    specs = {t['id']: t for t in ctx['topics']}
    out = []
    for tid in sorted(set(msgs) | set(owned)):
        spec = specs.get(tid) or dict(ctx['by_id'].get(tid) or {'id': tid, 'label': tid})
        path = os.path.join(inst.history_dir, tid + '.md')
        sig = file_sig(path)        # before reading: a save after it makes apply leave the file alone
        old = read_text(path)
        mine = owned.get(tid) == 'owned' and written.get(tid) == _h(old)
        section = transcript_section(ctx, tid, msgs[tid]) if tid in msgs else ''
        cur = next((m.group(0).rstrip('\n') for m in SECTION_RE.finditer(old) if m.group(1) == ctx['key']), None)
        if not mine and cur is not None and cur != section.rstrip('\n') and _h(cur) != parts.get(tid):
            out.append((spec, path, old, 'existing file kept as it is: its part from this import was changed by '
                        'hand since the import wrote it, so it is not updated', 'edited', sig, None))
            continue
        text = transcript_text(ctx, spec, old, mine, section)
        if not old:
            what = 'new file' if text else 'nothing'
        elif mine:
            what = 'rewritten (made by this import)' if text else 'removed (made by this import, nothing left in it)'
        elif any(m.group(1) == ctx['key'] for m in SECTION_RE.finditer(old)):
            what = 'existing file kept, its part from this import %s' % ('replaced' if section else 'removed')
        else:
            what = 'existing file kept, a part from this import appended' if section else 'kept as it is'
        out.append((spec, path, text, what, 'owned' if (mine or not old) else 'section', sig,
                    _h(section.rstrip('\n'))))
    return out


# ---------- seeded topic sessions ----------

def session_pairs(ctx, msgs, transcript, budget=SESSION_CHARS):
    """(pairs for sessions.seeded_session, numbers of the turns in them, number of turns left out): an opening
    note (what this is, where the whole conversation is, how many older messages are left out), the topic's
    imported messages in time order with their own text, the newest that fit into `budget` characters (a turn
    is never split), and a closing marker after which the session's new work follows."""
    items = []
    for m in msgs:
        mark, user = {'message': m['num']}, (m['user'] or '').strip()
        if not m['own']:
            mark['main_topic'] = m['other']
        if m['summary']:
            mark['summary'] = True
            user = SUMMARY_NOTE + '\n\n' + user      # would otherwise read as the owner's own words
        items.append((m['num'], user, (m['asst'] or '').strip() or NO_ANSWER, mark))
    kept, size = [], 0
    for it in reversed(items):
        size += len(it[1]) + len(it[2])
        if size > budget:
            break
        kept.append(it)
    kept.reverse()
    left = len(items) - len(kept)
    note = ('[Konvolut: the messages below are imported from the earlier conversation "%s" (Claude Code session %s): '
            'the owner\'s messages that belong to this topic and the agent\'s final answers, oldest first; tool calls '
            'and intermediate steps are not included. The whole conversation of this topic is in the file %s.'
            % (ctx['label'], ctx['sid'], transcript))
    if left:
        note += (' %d earlier messages of it are not loaded into this session, to keep it small: they are only in '
                 'that file.' % left)
    pairs = [(note + ']', 'Understood. When details beyond these messages are needed, I will search the file %s.'
              % transcript, {'note': 'start', 'left_out': left})]
    pairs += [(u, a, mark) for _, u, a, mark in kept]
    pairs.append((CLOSING_NOTE, 'Understood.', {'note': 'end'}))
    return pairs, [n for n, _, _, _ in kept], left


def session_plan(inst, ctx, msgs, topics, session_dir, budget=SESSION_CHARS):
    """What happens to the own session of each topic with imported messages: [{id, what, path, pairs, turns,
    left, content}], `what` one of: seed (no session yet: written), reseed (written by this import and not
    continued since: written again), same (written by this import, nothing new), continued (written by this
    import, continued by the owner since: left alone), exists (a session of the owner: left alone),
    first_thought (no session yet, but a first thought waits for it: left alone). `topics`: {id: topic};
    a topic apply has yet to create is not in it and counts as seed."""
    seeded = ctx['rec'].get('seeded') or {}
    labels = {t['id']: t['label'] for t in ctx['topics']}
    out = []
    for tid in sorted(msgs):
        t = topics.get(tid) or {}
        transcript = os.path.join(inst.history_dir, tid + '.md')
        pairs, turns, left = session_pairs(ctx, msgs[tid], transcript, budget)
        title = t.get('label') or labels.get(tid) or tid       # the session's name, as -n gives a new topic's
        item = {'id': tid, 'path': None, 'pairs': pairs, 'turns': turns, 'left': left, 'title': title,
                'content': _h(json.dumps([title, pairs], ensure_ascii=False))}
        if not t:
            item['what'] = 'seed'
            out.append(item)
            continue
        path = item['path'] = topic_session_path(session_dir, t.get('session'))
        if not path:        # check refuses such a map; it can only be an edit of state.json during apply
            raise KonvolutError('Topic "%s": its session id on the map ("%s") is not a plain file name inside the '
                                'session folder %s; nothing more was written.' % (tid, t.get('session'), session_dir))
        r = seeded.get(tid) if (seeded.get(tid) or {}).get('path') == path else None
        item['sig'] = file_sig(path)             # before reading: a later change makes apply leave the file alone
        if not item['sig']:
            item['what'] = 'first_thought' if (t.get('first_prompt') or '').strip() else 'seed'
        elif r and os.path.getsize(path) == r.get('size') and _h(read_text(path)) == r.get('hash'):
            item['what'] = 'same' if r.get('content') == item['content'] else 'reseed'
        else:
            item['what'] = 'continued' if r else 'exists'
        out.append(item)
    return out


def session_line(item, budget, done=True):
    n = len(item['turns'])
    held = '%d imported message%s' % (n, '' if n == 1 else 's')
    if item['left']:
        held += ' (the newest; %d earlier ones exceed %d characters and are only in the transcript file)' % (
            item['left'], budget)
    what = item['what']
    if what == 'seed':
        text = ('a new session holds its %s; opening the topic resumes it' if done else
                'gets a session holding its %s') % held
    elif what == 'reseed':
        text = ('the session this import wrote, not continued since, now holds its %s' if done else
                'the session this import wrote, not continued since, is written again with its %s') % held
    elif what == 'same':
        text = 'the session this import wrote is unchanged'
    elif what == 'continued':
        text = ('the session this import wrote has been continued since and is left as it is' +
                ('; the new imported messages are in the card\'s Conversation tab and the transcript file only'
                 if item.get('changed', True) else ''))
    elif what == 'first_thought':
        text = ('its session has not started yet and a first thought waits for it, so it is not seeded; its imported '
                'conversation is in the card\'s Conversation tab and the transcript file')
    elif what == 'appeared':
        text = 'its session file appeared while the import was writing it and is left as it is'
    else:
        text = ('already has a session; its imported conversation is in the card\'s Conversation tab and the '
                'transcript file')
    return '  %s: %s' % (item['id'], text)


# ---------- summary ----------

def new_map_workdir(inst, index, workdir=None):
    """The folder the topic sessions of a new map run in: the project folder the map was found from (a map
    of a project belongs to it); else --workdir; else the folder Claude Code filed the old session under,
    when the session ran there; else the first folder it ran in; else the current folder."""
    if inst.project:
        return inst.project
    src = index.get('source', {})
    return os.path.abspath(workdir or src.get('project_cwd') or src.get('cwd') or os.getcwd())


def summary_text(inst, ctx):
    T, msgs = ctx['turns'], messages(ctx)
    idx = ctx['index']
    L = ['Import of Claude Code session %s (%d turns, %s to %s) into the map in %s'
         % (ctx['sid'], len(T), _when(idx.get('first_ts')), _when(idx.get('last_ts')), inst.home)]
    if not ctx['has_map']:
        L.append('There is no map in this home yet: it will be created (topic sessions will run in %s).'
                 % new_map_workdir(inst, idx, ctx.get('workdir')))
    if ctx['old_turns']:
        L.append('This session was imported before (%d turns); new turns now: %d.%s' % (
            ctx['old_turns'], len(T) - ctx['old_turns'],
            ' The answer of turn %d has grown since and is refreshed.' % ctx['old_turns'] if ctx['grown'] else ''))
    else:
        L.append('First import of this session.')
    L += ['', 'Topics (%d):' % len(ctx['topics'])]
    for t in ctx['topics']:
        ms = msgs.get(t['id'], [])
        c, d, before, present = card_plan(inst, ctx, t)
        state = {'new': 'NEW', 'recreate': 'NEW (made by the earlier import, removed since: made again)',
                 'created_before': 'made by the earlier import', 'existing': 'on the map'}[t['status']]
        extra = []
        if before:
            extra.append('%d applied before' % before)
        if present:
            extra.append('%d already in the card' % present)
        L.append('  %-14s "%s" (%s), family %s: %s. %d turns as main topic, %d as second; card: +%d conclusions, '
                 '+%d debts%s' % (t['id'], t['label'], t['name'], t['family'], state,
                                  sum(1 for m in ms if m['own']), sum(1 for m in ms if not m['own']), len(c), len(d),
                                  ' (%s)' % ', '.join(extra) if extra else ''))
    if ctx['new_families']:
        L.append('New families: ' + ', '.join('%s "%s"' % kv for kv in ctx['new_families'].items()))
    L += ['', 'Links to add (%d):' % len(ctx['links_add'])]
    L += ['  %s -> %s: %s' % (l['from'], l['to'], MODES[l['mode']]) for l in ctx['links_add']] or ['  (none)']
    if ctx['links_kept']:
        L.append('Links already on the map, kept as they are: ' + ', '.join(
            '%s -> %s (%s)' % (l['from'], l['to'], MODES[l['mode_on_map']]) for l in ctx['links_kept']))
    if ctx['links_gone']:
        L.append('Links an earlier import added and the owner removed, not added again: ' + ', '.join(
            '%s -> %s' % (l['from'], l['to']) for l in ctx['links_gone']))
    unsure = [(n, a) for n, a in sorted(ctx['assign'].items()) if a['unsure']]
    L += ['', 'Unsure assignments (%d):' % len(unsure)]
    gist = {m['num']: m['gist'] for ms in msgs.values() for m in ms}
    L += ['  #%d -> %s%s: %s' % (n, a['topic'], ' (also %s)' % a['second'] if a['second'] else '', gist.get(n, ''))
          for n, a in unsure] or ['  (none)']
    L += ['', 'Files:',
          '  %s: %d messages under the key %s, shown as "%s #N"; messages of other sessions are kept'
          % (inst.past_messages_path, sum(len(v) for v in msgs.values()), ctx['key'], ctx['label'])]
    for spec, path, text, what, *_ in transcript_plan(inst, ctx, msgs):
        L.append('  %s: %s' % (path, what))
    L.append('  %s: what this import did' % migrations_path(inst))
    return '\n'.join(L)


def check(inst, d):
    d, index, turns, plan = load_work(d)
    st, has_map = load_map(inst)
    errors, ctx = validate(inst, index, turns, plan, st, has_map, load_migrations(inst))
    if errors:
        raise KonvolutError('The plan %s has %d problem(s); nothing was written:\n- %s'
                            % (os.path.join(d, 'plan.json'), len(errors), '\n- '.join(errors)))
    items = session_plan(inst, ctx, messages(ctx), topics_by_id(st), inst.session_dir()) if has_map else \
        session_plan(inst, ctx, messages(ctx), {}, '')
    L = ['', 'Topic sessions (apply writes the imported messages into a topic\'s own session when it has none yet, '
         'so that opening the topic resumes them; at most %d characters per topic; --no-sessions skips this):'
         % SESSION_CHARS] + [session_line(it, SESSION_CHARS, done=False) for it in items]
    return (summary_text(inst, ctx) + '\n' + '\n'.join(L) +
            '\n\nThe check passed. Nothing has been written; to write it into the map: '
            + map_command(inst, ['migrate', 'apply', d]))


# ---------- apply ----------

def _save_record(inst, migrations, sid, rec):
    migrations['sessions'][sid] = rec
    _write_if_changed(migrations_path(inst), _dump(migrations))


def apply(inst, d, workdir=None, seed=True, session_chars=SESSION_CHARS):
    """Writes the plan into the map under the write lock, after checking it again; with `seed`, also the
    imported messages into topic sessions that do not exist yet (see session_plan). Returns a report."""
    if inst.project and workdir and os.path.abspath(os.path.expanduser(workdir)) != inst.project:
        raise KonvolutError('The map in %s is the map of the project %s, so its sessions cannot run in %s. For the '
                            'map of that folder give --project %s instead of --workdir; for a map in a folder of '
                            'your choice, --home FOLDER.' % (inst.home, inst.project, workdir, workdir))
    d, index, turns, plan = load_work(d)
    os.makedirs(inst.run_dir, exist_ok=True)
    with WriteLock(inst.lock_path, timeout=30):
        st, has_map = load_map(inst)
        migrations = load_migrations(inst)
        errors, ctx = validate(inst, index, turns, plan, st, has_map, migrations)
        if errors:
            raise KonvolutError('The plan %s has %d problem(s); nothing was written:\n- %s'
                                % (os.path.join(d, 'plan.json'), len(errors), '\n- '.join(errors)))
        ctx['workdir'] = workdir
        report = summary_text(inst, ctx)
        sid = ctx['sid']
        orig = json.loads(json.dumps(ctx['rec']))       # the record as it was, to see whether anything changed
        rec = json.loads(json.dumps(ctx['rec']))
        now = datetime.datetime.now().isoformat(timespec='seconds')
        rec.setdefault('first_applied', now)
        rec.update(key=ctx['key'], label=ctx['label'], source=index['source'])
        to_create = [t for t in ctx['topics'] if t['status'] in ('new', 'recreate')]
        if not has_map:
            write_default_config(inst.home, new_map_workdir(inst, index, workdir))
            for p in (inst.cards_dir, inst.data_dir, inst.history_dir):
                os.makedirs(p, exist_ok=True)
            MapState(inst).save(st)
        if to_create:
            # recorded before the topics exist: an apply cut short is then still recognised as this import
            rec['created'] = sorted(set(rec.get('created') or []) | {t['id'] for t in to_create})
            _save_record(inst, migrations, sid, rec)

        def change_map(s):
            for fid, label in ctx['new_families'].items():
                s.setdefault('families', {}).setdefault(fid, label)
            ids = {t['id'] for t in s['topics']}
            for t in to_create:
                if t['id'] not in ids:
                    add_named_topic(inst, s, t['id'], t['label'], t['name'], t['family'], t['about'])
            pairs = {(l['from'], l['to']) for l in s['links']}
            for l in ctx['links_add']:
                if (l['from'], l['to']) not in pairs:
                    s['links'].append({'from': l['from'], 'to': l['to'], 'mode': l['mode']})
            if not has_map or not s.get('default'):
                s['default'] = ctx['default']
        if to_create or ctx['new_families'] or ctx['links_add'] or not has_map:
            MapState(inst).update(change_map)
        rec['links'] = sorted({tuple(x) for x in rec.get('links') or []} |
                              {(l['from'], l['to']) for l in ctx['links_add']})
        rec['links'] = [list(x) for x in rec['links']]
        # the record is saved after every step that wrote something: an apply cut short loses at most the
        # step in progress, and its retry does not add again what was written before
        save = lambda: _save_record(inst, migrations, sid, rec)
        save()

        items = dict(rec.get('items') or {})
        for spec in ctx['topics']:
            add_c, add_d, _, _ = card_plan(inst, ctx, spec)
            if add_c or add_d:
                cards.update_card(inst, spec['id'], lambda c, a=add_c, b=add_d: _add_items(c, a, b), spec['name'])
            keys = [it['key'] for it in spec['conclusions'] + spec['debts']]
            if keys:
                items[spec['id']] = sorted(set(items.get(spec['id']) or []) | set(keys))
                rec['items'] = items
                save()
        rec['items'] = items

        msgs = messages(ctx)
        past = ctx['past'] or {}
        ptopics = past.get('topics') if isinstance(past.get('topics'), dict) else {}
        merged = {}
        for tid in sorted(set(ptopics) | set(msgs)):
            keep = [m for m in (ptopics.get(tid) or []) if not (isinstance(m, dict) and m.get('session') == ctx['key'])]
            allm = keep + msgs.get(tid, [])
            allm.sort(key=lambda m: str(m.get('ts') or '') if isinstance(m, dict) else '')
            if allm:
                merged[tid] = allm
        past['topics'] = merged
        labels = past.get('sessions') if isinstance(past.get('sessions'), dict) else {}
        labels[ctx['key']] = {'short': ctx['label'] + ' #{n}',
                              'title': 'message {n} of the earlier conversation "%s" (Claude Code session %s)'
                                       % (ctx['label'], sid)}
        past['sessions'] = labels
        _write_if_changed(inst.past_messages_path, _dump(past))

        transcripts = dict(rec.get('transcripts') or {})
        hashes = dict(rec.get('transcript_hashes') or {})
        parts = dict(rec.get('section_hashes') or {})
        moved = []          # files saved by someone else between their reading above and the write
        for spec, path, text, what, own, sig, part in transcript_plan(inst, ctx, msgs):
            tid = spec['id']
            if own == 'edited':
                continue            # left as it is, and so is what the record says about it
            if text is None:
                if sig:
                    if file_sig(path) != sig:
                        moved.append(path)
                        continue
                    os.remove(path)
            elif (read_text(path) != text or not os.path.exists(path)) and not atomic_write(path, text, expect_sig=sig):
                moved.append(path)
                continue
            if tid in msgs:
                transcripts[tid], parts[tid] = own, part
                if own == 'owned':
                    hashes[tid] = _h(text)      # an edit by anyone else makes the file no longer this import's
                else:
                    hashes.pop(tid, None)
            else:
                for x in (transcripts, hashes, parts):
                    x.pop(tid, None)
            rec.update(transcripts=transcripts, transcript_hashes=hashes, section_hashes=parts)
            save()
        rec.update(transcripts=transcripts, transcript_hashes=hashes, section_hashes=parts)
        if seed:
            lines = seed_sessions(inst, ctx, msgs, rec, session_chars, save)
        else:
            lines = ['  not written (--no-sessions): the imported messages are in the cards\' Conversation tabs '
                     'and the transcript files']
        rec['turns'] = [{'n': t['n'], 'uuid': t['uuid'], 'hash': t['hash'], 'reply': _h(t['reply'])} for t in turns]
        if {k: v for k, v in rec.items() if k != 'last_applied'} != {k: v for k, v in orig.items()
                                                                        if k != 'last_applied'}:
            rec['last_applied'] = now
            _save_record(inst, migrations, sid, rec)
    if moved:
        report += '\n\nNot written:\n' + '\n'.join('  %s: changed during apply; run apply again' % p for p in moved)
    return (report + '\n\nTopic sessions:\n' + '\n'.join(lines or ['  (no topic has imported messages)']) +
            '\n\nApplied. A topic whose tab is open now shows its imported conversation only after it starts again: '
            'close its tab and open the topic again (a seeded session is then resumed; a session that was there '
            'before learns where its imported conversation is).')


def seed_sessions(inst, ctx, msgs, rec, budget, save):
    """Writes the seeded topic sessions (see session_plan) and records them in rec, calling save() after each
    one; returns report lines."""
    now = Instance(inst.home, env={})          # the settings as they are now (apply may have just written them)
    cwd = now.workdir
    items = session_plan(inst, ctx, msgs, topics_by_id(MapState(inst).load()), now.session_dir(), budget)
    seeded = dict(rec.get('seeded') or {})
    version = None
    for it in items:
        old = seeded.get(it['id']) or {}
        it['changed'] = old.get('content') != it['content']
        if it['what'] not in ('seed', 'reseed'):
            continue
        version = version or claude.installed_version(now.claude) or sessions.FALLBACK_VERSION
        sid = os.path.splitext(os.path.basename(it['path']))[0]
        text = sessions.seeded_session(sid, cwd, version, it['pairs'], title=it['title'])
        # written only if the file is still as it was a moment ago: no session that started meanwhile is lost.
        # A first seed is created only if there is no file of that name, in one step; a seed written again
        # replaces the file after comparing its signature (a save in the instant between the two is not seen).
        if not (atomic_write(it['path'], text, expect_sig=it['sig']) if it['sig'] else create_new(it['path'], text)):
            it['what'] = 'appeared'
            continue
        seeded[it['id']] = {'session': sid, 'path': it['path'], 'size': len(text.encode('utf-8')), 'hash': _h(text),
                            'content': it['content'], 'turns': it['turns'], 'left_out': it['left']}
        rec['seeded'] = seeded
        save()
    rec['seeded'] = seeded
    return [session_line(it, budget) for it in items]


def _add_items(card, conclusions, debts):
    have = {k: {_norm(it['text']) for it in card.items(k)} for k in ('conclusions', 'debts')}
    for it in conclusions:
        if _norm(it['text']) not in have['conclusions']:
            card.add('conclusions', {'t': 'c', 'date': it['date'], 'text': it['text']})
    for it in debts:
        if _norm(it['text']) not in have['debts']:
            card.add('debts', {'t': 'd', 'num': None, 'status': it['status'], 'until': it['until'],
                               'date': it['date'] or cards.fmt_date(cards.today()), 'text': it['text']})


# ---------- the skill ----------

def skills_dir(env=None):
    """The personal skills folder of Claude Code: $CLAUDE_CONFIG_DIR/skills or ~/.claude/skills."""
    env = os.environ if env is None else env
    base = env.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')
    return os.path.join(base, 'skills')


def install_skill(executable, dest_root=None):
    """Copies the skill folder into the personal skills folder; returns where it went."""
    if not os.path.isfile(os.path.join(SKILL_DIR, 'SKILL.md')):
        raise KonvolutError('The skill is not found at %s (konvolut runs from a checkout of its repository).'
                            % SKILL_DIR)
    dest = os.path.join(dest_root or skills_dir(), SKILL_NAME)
    shutil.copytree(SKILL_DIR, dest, dirs_exist_ok=True)
    p = os.path.join(dest, 'SKILL.md')
    text = read_text(p)
    atomic_write(p, SKILL_PATH_LINE.sub(lambda m: 'Command path: `%s`' % executable, text, count=1))
    return dest


# ---------- command line ----------

USAGE = '''Usage: konvolut [--home PATH | --project PATH] migrate COMMAND   (--home and --project may also follow)
  extract SESSION [--out DIR]    SESSION: a .jsonl file or a session id; writes turns, chunks and an index
                                 to DIR (default: <home>/migrate/<session id>)
  check DIR                      validate DIR/plan.json against the turns and the map, show what would change
  apply DIR [--workdir PATH] [--no-sessions] [--session-chars N]
                                 write the plan into the map. A new map of a project folder (--project or
                                 the current folder) runs its sessions there; a new map in a folder given
                                 with --home or $KONVOLUT_HOME runs them in PATH, default: the folder the old
                                 session was started in. A topic without a session of its own gets one
                                 holding its imported messages, the newest N characters (default 400000),
                                 unless --no-sessions
  install-skill                  copy the konvolut-migrate skill into your Claude Code skills folder'''


def run(inst, args, make_instance=None):
    """konvolut migrate ...; returns the exit code. make_instance(home, project), when given, opens the map
    (config.open_map) with the --home or --project given after the command, only for the commands that use
    a map; it replaces `inst`."""
    opts, rest = {}, []
    i = 0
    while i < len(args):
        a = args[i]
        name = a.split('=', 1)[0]
        if name == '--no-sessions':
            opts[name] = True
            i += 1
            continue
        if name in ('--out', '--home', '--project', '--workdir', '--session-chars'):
            if '=' in a:
                opts[name] = a.split('=', 1)[1]
                i += 1
            elif i + 1 < len(args):
                opts[name] = args[i + 1]
                i += 2
            else:
                raise KonvolutError('%s needs a %s.' % (name, 'number' if name == '--session-chars' else 'folder'))
            continue
        rest.append(a)
        i += 1
    sub = rest[0] if rest else ''
    if make_instance and sub in ('extract', 'check', 'apply') and len(rest) == 2:
        inst = make_instance(opts.get('--home'), opts.get('--project'))
    if sub == 'extract' and len(rest) == 2:
        out, index = extract(inst, rest[1], opts.get('--out'))
        print(extract_text(inst, out, index))
        return 0
    if sub == 'check' and len(rest) == 2:
        print(check(inst, rest[1]))
        return 0
    if sub == 'apply' and len(rest) == 2:
        chars = opts.get('--session-chars', str(SESSION_CHARS))
        if not chars.isdigit() or int(chars) < 1:
            raise KonvolutError('--session-chars needs a positive number of characters, not "%s".' % chars)
        print(apply(inst, rest[1], opts.get('--workdir'), seed=not opts.get('--no-sessions'),
                    session_chars=int(chars)))
        return 0
    if sub == 'install-skill' and len(rest) == 1:
        dest = install_skill(executable())
        print('Installed the skill %s in %s. Claude Code picks it up in new sessions started in any folder.'
              % (SKILL_NAME, dest))
        return 0
    print(USAGE)
    return 2
