// Talking to the server: polling the map state and applying it to the store, and sending changes.
//
// Ordering rules (the page depends on them):
//  - moves and focus changes (post) go one at a time, in order; while any is pending, poll answers are
//    not applied, unless the poll was forced (poll(true) after creating a topic)
//  - while a point is being dragged only the live numbers of poll answers are applied; the drawn topics are
//    rebuilt after the drag, and the current topic is taken from the server after the drag or, while the
//    press has not moved the point yet, at once
//  - focus is optimistic: a clicked point is current at once, the server's answer may correct it
//  - the drawn topics are rebuilt only when the map version changes; otherwise only their live numbers change
//  - a card or conversation answer, or its failure, is applied only for the current topic and only if no
//    newer request was sent; a card brought by the answer of a change makes the card read still on its way
//    void (sent before the change, it would show the card as it was before it) and, as that read may as well
//    have been sent after a later change, the card is read once more; the card is also reloaded when the
//    current topic changes, the map is rebuilt, the topic's card file changed, after every move or focus
//    answer and after link changes
//  - a request of the terminal (Ctrl+Alt+N, Ctrl+Alt+Space) is handled once per number, and not at all while the
//    search is open (the keyboard stays in it)
//  - a request to a topic's session (a card's check, build, check all, process, or withdrawing one) is sent at
//    once, as a card change is; its state comes with the polls (the state's "requests"), and one poll is made at
//    once after it was taken, so its line on the card does not wait for the next one
//  - the settings of a poll answer replace the page's only when no edit of the settings panel and no answer of
//    its save came after the poll was sent, and no save is on its way (settings.js)
import { store, setState } from './store.js';
import { R_K, MIN_MSGS } from './constants.js';
import { askView } from './view.js';
import { toast } from './components/Toast.js';
import { rememberFocus } from './components/Card.js';
import { openNew } from './components/NewTopicDialog.js';
import { focusMap } from './components/TerminalPane.js';
import { settingsMark, settingsFromServer } from './settings.js';

const NO_SERVER = 'The map server is not responding';
let queue = Promise.resolve();
let cardReq = 0, histReq = 0;
let cardWait = 0;          // number of the card read still on its way, 0 when none is
let uiSeen = null;         // number of the last request of the terminal that was handled

function postJson(path, body) {
  return fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    .then(function (r) { return r.json(); });
}

// moves and focus changes: one at a time, in order; while any is pending, polls are not applied
function post(path, body) {
  store.pending++;
  queue = queue.then(function () {
    return postJson(path, body)
      .then(function (res) {
        if (!res.ok && res.message) toast(res.message);
        if (res.current && res.current !== store.cur) { setState({ cur: res.current }); askView(true, true); }
        loadCard();
      })
      .catch(function () { toast(NO_SERVER); });
  }).then(function () { store.pending--; });
}

// changes of a card or of the map: sent at once; the answer's card is shown when it is the current one
export function call(path, body) {
  return postJson(path, body)
    .then(function (res) {
      if (!res.ok && res.message) toast(res.message);
      if (res.card && res.card.id === store.cur) {
        // A read still on its way is void: sent before the change, it would undo it on screen. It may also
        // have been sent after a later change (a link removed meanwhile) whose card this answer does not
        // know, so the card is read again; polls would not, as nothing they compare differs then.
        const again = cardWait !== 0;
        cardReq++;
        showCard(res.card);
        if (again) loadCard();
      }
      return res;
    })
    .catch(function () { toast(NO_SERVER); return { ok: false }; });
}

// a request to a topic's session (delivery.py): the answer's message is the toast, a refusal's too (call)
export function request(body) {
  return call('/api/request', body).then(function (res) {
    if (res.ok) { toast(res.message); poll(); }
    return res;
  });
}

export function createTopic(body) {
  return postJson('/api/topic/create', body);
}

// a server started before it had these changes knows nothing of them
function oldServerWords(res, what) {
  return res.message === 'not found' ? Object.assign({}, res, { message: 'Restart the map to ' + what + '.' }) : res;
}

// A new full name of a topic (the card's head): the page shows it at once, with the short name the server gives
// back, and reads the map again, which then has it too.
export function renameTopic(id, name) {
  return postJson('/api/topic/rename', { id: id, name: name })
    .then(function (res) { return oldServerWords(res, 'rename topics'); })
    .catch(function () { return { ok: false, message: NO_SERVER }; })
    .then(function (res) {
      if (!res.ok) { toast(res.message || 'Could not rename the topic.'); return res; }
      const t = store.byId[id];
      if (t) { t.name = res.name; t.label = res.label; }
      setState({});
      poll(true);
      return res;
    });
}

// Deleting a topic (DeleteDialog.js); session: Claude Code's files of its conversation go too. The topic the server
// makes current instead (a neighbour) is current at once; the map is read again, without the deleted topic.
export function deleteTopic(id, session) {
  return postJson('/api/topic/delete', { id: id, session: session })
    .then(function (res) { return oldServerWords(res, 'delete topics'); })
    .catch(function () { return { ok: false, message: NO_SERVER }; })
    .then(function (res) {
      if (res.ok) {
        toast(res.message);
        if (res.current && res.current !== store.cur && store.byId[res.current]) setCur(res.current);
        poll(true);
      }
      return res;
    });
}

function setCur(id) {                     // shown at once, the server confirms
  setState({ cur: id });
  askView(true, true);
  loadCard();
}

export function focusTopic(id) {
  if (id !== store.cur && store.byId[id]) setCur(id);
  post('/api/focus', { id: id, source: 'canvas' });
}

// an arrow key: the neighbour is current at once, the server makes the same move
export function moveTo(next, dir) {
  setCur(next);
  post('/api/move', { dir: dir, source: 'canvas' });
}

// Ctrl+Alt+arrow on the terminal side while the topic has no frame: the move the terminal's own key makes
export function moveFromTerminal(dir) {
  post('/api/move', { dir: dir, source: 'terminal' });
}

/* ---------- the card ---------- */

function showCard(c) {
  rememberFocus();                        // a focused control whose row moves to another list gets the focus back
  setState({ card: c, cardMsg: null });
}

// the card shown is not the current version of the current topic's card
function cardOutdated(t) {
  const c = store.card;
  return t.card !== (c ? c.sig : null) || (c ? c.id : null) !== store.cur;
}

export function loadCard() {
  const id = store.cur;
  if (store.oldServer || !id) {
    setState({ cardMsg: store.oldServer ? 'The card appears once the map is restarted.' : '' });
    return;
  }
  const req = cardWait = ++cardReq;
  fetch('/api/card?id=' + encodeURIComponent(id), { cache: 'no-store' })
    .then(function (r) { return r.json(); })
    .then(function (c) {
      if (req === cardWait) cardWait = 0;
      if (req !== cardReq || id !== store.cur) return;
      if (!c.ok) throw new Error(c.message || 'error');
      showCard(c);
    })
    .catch(function (e) {
      if (req === cardWait) cardWait = 0;
      if (req !== cardReq || id !== store.cur) return;
      setState({ cardMsg: 'Could not load the card: ' + e.message });
    });
}

/* ---------- the Conversation tab ---------- */

// the topic the tab shows or is loading, null while nothing is loaded (another tab is selected)
export function historyShown() {
  return store.hist ? store.hist.id : null;
}

export function loadHistory() {
  const id = store.cur, req = ++histReq, h = store.hist;
  // loaded again for the same topic (Refresh), the messages stay on screen until the new ones come, so the
  // place being read in the card stays where it is
  setState({ hist: { id: id, req: req, res: h && h.id === id ? h.res : undefined } });
  function latest() { return store.tab === 'conversation' && store.cur === id && req === histReq; }
  fetch('/api/history?id=' + encodeURIComponent(id), { cache: 'no-store' })
    .then(function (r) { return r.json(); })
    .then(function (res) {
      if (!res.ok) throw new Error(res.message || 'error');
      if (latest()) setState({ hist: { id: id, req: req, res: res } });
    })
    .catch(function (e) {
      if (latest()) setState({ hist: Object.assign({}, store.hist, { error: e.message }) });
    });
}

/* ---------- the map state ---------- */

// a request from the terminal (Ctrl+Alt+N, Ctrl+Alt+Space) comes with the state
function handleUi(ui) {
  if (!ui) return;
  if (uiSeen === null) { uiSeen = ui.n; return; }      // a request made before this page loaded is not replayed
  if (ui.n !== uiSeen) {
    uiSeen = ui.n;
    if (store.searchOpen) return;                       // the search is modal: the keyboard stays in it
    if (ui.action === 'new_topic' && ui.age < 15) openNew();
    else if (ui.action === 'focus_map' && ui.age < 15 && !store.newOpen) focusMap();   // not under the open dialog
  }
}

function apply(st, mark) {
  // While a point is dragged, the live numbers are still applied (work, questions, replies, debts, open
  // sessions, the card's version): a drag whose button release never reached the page would otherwise keep
  // every mark as it was at the press. The map version stays as it was, so the drawn topics are not rebuilt
  // under the pressed point; the first poll after the drag brings it. Once the point has moved, the current
  // topic stays too, so the view does not slide away from it, and the conversation count with it (the server
  // counts its own current topic). Before the point moves the press is still a click to be, and the current
  // topic follows the server (if it is drawn), so a press whose release was lost does not keep the old one.
  const d = store.dragging;
  if (d) {
    const cur = !d.moved && store.byId[st.current] ? st.current : store.cur;
    st = Object.assign({}, st, { version: store.version, current: cur,
      history_count: cur === st.current ? st.history_count : store.live.history_count });
  }
  const oldServer = st.version === undefined;
  const rebuilt = !store.live || st.version !== store.version;
  let byId = store.byId, topics;
  if (rebuilt) {                            // new topic, moved point, links: the drawn topics are built anew
    byId = {};
    topics = st.topics.map(function (t) {
      t.r = R_K * Math.sqrt(Math.max(MIN_MSGS, t.msg_count || 0));
      byId[t.id] = t;
      return t;
    });
  } else {
    st.topics.forEach(function (t) {        // live numbers onto the drawn topics
      const n = byId[t.id];
      if (n) {
        n.open = t.open; n.unread = t.unread; n.card = t.card; n.neighbours = t.neighbours;
        n.working = t.working; n.waiting = t.waiting; n.background = t.background;
        n.replied = t.replied; n.replied_at = t.replied_at;
      }
    });
    topics = st.topics.map(function (t) { return byId[t.id]; }).filter(Boolean);
  }
  const curChanged = st.current !== store.cur;
  setState({ live: st, version: st.version, topics: topics, byId: byId, cur: st.current, oldServer: oldServer, serverDown: false,
    embedded: !!st.term && st.term.kind === 'embedded' });
  if (rebuilt || curChanged) askView(!rebuilt, curChanged, rebuilt);
  const t = byId[st.current];
  if (t && (oldServer ? rebuilt : (rebuilt || curChanged || cardOutdated(t)))) loadCard();
  settingsFromServer(st.settings, mark);
  handleUi(st.ui);
}

export function poll(force) {
  if (store.pending && !force) return;
  const mark = settingsMark();
  fetch('/api/state', { cache: 'no-store' })
    .then(function (r) { return r.json(); })
    .then(function (st) { if (!store.pending || force) apply(st, mark); })
    .catch(function () { setState({ serverDown: true }); });
}
