// Talking to the server: polling the map state and applying it to the page, and sending changes.
import { store } from './store.js';
import { toast } from './dom.js';
import { build, render } from './canvas.js';
import { layoutView, restoreSavedView } from './view.js';
import { loadCard, renderCard, cardOutdated } from './card.js';
import { handleUi } from './new-topic.js';
import { renderStatus, showServerDown } from './header.js';

const NO_SERVER = 'The map server is not responding';
let queue = Promise.resolve();

function postJson(path, body) {
  return fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    .then(function (r) { return r.json(); });
}

// moves and focus changes: one at a time, in order; while any is pending, polls are not applied
export function post(path, body) {
  store.pending++;
  queue = queue.then(function () {
    return postJson(path, body)
      .then(function (res) {
        if (!res.ok && res.message) toast(res.message);
        if (res.current && res.current !== store.cur) { store.cur = res.current; layoutView(true, true); }
        render();
        loadCard();
      })
      .catch(function () { toast(NO_SERVER); });
  }).then(function () { store.pending--; });
}

// changes of a card or of the map: sent at once; the answer's card is drawn when it is the current one
export function call(path, body) {
  return postJson(path, body)
    .then(function (res) {
      if (!res.ok && res.message) toast(res.message);
      if (res.card && res.card.id === store.cur) renderCard(res.card);
      return res;
    })
    .catch(function () { toast(NO_SERVER); return { ok: false }; });
}

export function focusTopic(id) {
  if (id !== store.cur && store.byId[id]) { store.cur = id; render(); layoutView(true, true); loadCard(); }   // show it at once, the server confirms
  post('/api/focus', { id: id, source: 'canvas' });
}

function apply(st) {
  if (store.dragging) return;
  store.oldServer = st.version === undefined;
  let rebuilt = false;
  if (!store.state || st.version !== store.version || store.oldServer && !store.state) {
    store.state = st; store.version = st.version; build(); rebuilt = true;
  } else {
    store.state = st;
    st.topics.forEach(function (t) {           // live numbers onto the built nodes
      const n = store.byId[t.id];
      if (n) {
        n.open = t.open; n.unread = t.unread; n.card = t.card; n.neighbours = t.neighbours;
        n.working = t.working; n.waiting = t.waiting; n.background = t.background;
        n.replied = t.replied; n.replied_at = t.replied_at;
      }
    });
    store.state.topics = store.state.topics.map(function (t) { return store.byId[t.id] || t; });
  }
  if (rebuilt) store.state.topics = store.state.topics.map(function (t) { return store.byId[t.id]; });
  renderStatus(st);
  const curChanged = st.current !== store.cur;
  store.cur = st.current;
  store.live = st;
  const sig = [store.cur, (st.open || []).join(), st.launching || '', (st.queue || []).join(), st.notice || '', st.history_count,
    st.topics.map(function (t) {
      return [t.open, t.unread, t.working ? 1 : 0, t.waiting ? 1 : 0, t.background || 0, t.replied ? t.replied_at : ''].join('/');
    }).join()].join('|');
  if (rebuilt || sig !== store.lastSig) { store.lastSig = sig; render(); }
  if (rebuilt) restoreSavedView();             // the view the owner left before reloading the page
  if (rebuilt || curChanged) layoutView(!rebuilt, curChanged);
  const t = store.byId[store.cur];
  if (t && (store.oldServer ? rebuilt : (rebuilt || curChanged || cardOutdated(t)))) loadCard();
  handleUi(st.ui);
}

export function poll(force) {
  if (store.pending && !force) return;
  fetch('/api/state', { cache: 'no-store' })
    .then(function (r) { return r.json(); })
    .then(function (st) { if (!store.pending || force) apply(st); })
    .catch(showServerDown);
}
