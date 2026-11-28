// The card of the current topic: debts, inbox, conclusions and links.
import { store } from './store.js';
import { MODES, MODE_CLS, MODE_SHORT, MODE_LONG } from './constants.js';
import { el, h, button, toast } from './dom.js';
import { shortDate, visitTime, addDays } from './dates.js';
import { famClass } from './canvas.js';
import { call, focusTopic } from './api.js';

let cardSig = null, cardFor = null, cardJson = '', cardData = null, cardReq = 0;
let deferOpen = null;      // number of the debt whose date field is open
let aboutOpen = false;

// the card shown is not the current version of the current topic's card
export function cardOutdated(t) {
  return t.card !== cardSig || cardFor !== store.cur;
}

export function renderCardHead() {
  const t = store.byId[store.cur];
  if (!t) return;
  document.getElementById('c-swatch').className = 'swatch ' + famClass(t.family);
  document.getElementById('c-fam').textContent = (store.state.families || {})[t.family] || '';
  document.getElementById('c-name').textContent = t.name;
  const hc = store.live.history_count;
  document.getElementById('hist-btn').textContent = 'Conversation' + (hc !== undefined ? ' (' + hc + ')' : '');
}

export function loadCard() {
  const cur = store.cur;
  if (store.oldServer || !cur) {
    const m = document.getElementById('card-msg');
    m.hidden = false;
    m.textContent = store.oldServer ? 'The card appears once the map is restarted.' : '';
    document.getElementById('c-cols').hidden = store.oldServer;
    return;
  }
  const id = cur, req = ++cardReq;
  fetch('/api/card?id=' + encodeURIComponent(id), { cache: 'no-store' })
    .then(function (r) { return r.json(); })
    .then(function (c) {
      if (req !== cardReq || id !== store.cur) return;
      if (!c.ok) throw new Error(c.message || 'error');
      renderCard(c);
    })
    .catch(function (e) {
      if (id !== store.cur) return;
      const m = document.getElementById('card-msg');
      m.hidden = false;
      m.textContent = 'Could not load the card: ' + e.message;
    });
}

function newMark(parent, isNew) {
  if (isNew) h('span', 'new-mark', parent, 'new').title = 'Added or changed since your last visit to this topic';
}

function itemLi(parent, it, extraCls) {
  return h('li', 'it' + (it.new ? ' is-new' : '') + (extraCls ? ' ' + extraCls : ''), parent);
}

function setStatus(c, d, status, until) {
  const body = { id: c.id, num: d.num, status: status };
  if (until) body.until = until;
  return call('/api/debt/status', body).then(function (res) {
    if (res.ok) {
      deferOpen = null;
      toast('Debt [' + d.num + ']: ' + { done: 'done', dropped: 'dropped', deferred: 'deferred until ' + until, open: 'open again' }[status]);
    }
  });
}

function debtItem(parent, c, d) {
  const li = itemLi(parent, d);
  const tx = h('div', 'it-text', li);
  h('span', 'it-num', tx, '[' + d.num + ']');
  tx.appendChild(document.createTextNode(d.text));
  newMark(tx, d.new);
  const acts = h('div', 'acts', li);
  const meta = h('span', 'it-meta', acts);
  if (d.state === 'open') {
    meta.textContent = d.status === 'deferred' ? 'was deferred until ' + d.until + ', the date has passed' : (d.date ? 'open since ' + d.date : '');
    if (!meta.textContent) acts.removeChild(meta);
    button('act', 'done', 'Mark the debt as done', 'done-' + d.num, function () { setStatus(c, d, 'done'); }, acts);
    button('act', 'drop', 'No longer needed: mark it as dropped', 'drop-' + d.num, function () { setStatus(c, d, 'dropped'); }, acts);
    if (deferOpen === d.num) {
      const inp = h('input', null, acts);
      inp.type = 'date';
      inp.min = addDays(c.today, 1);
      inp.value = inp.dataset.keep || addDays(c.today, 7);
      inp.dataset.fkey = 'defer-date-' + d.num;
      inp.setAttribute('aria-label', 'Defer until');
      button('act is-primary', 'defer', 'Defer until the chosen date', 'defer-ok-' + d.num, function () {
        if (!inp.value) { toast('Pick a date'); return; }
        setStatus(c, d, 'deferred', inp.value);
      }, acts);
      button('act', 'cancel', null, 'defer-cancel-' + d.num, function () { deferOpen = null; renderCard(cardData, true); }, acts);
      inp.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') { e.preventDefault(); setStatus(c, d, 'deferred', inp.value); }
        if (e.key === 'Escape') { e.stopPropagation(); deferOpen = null; renderCard(cardData, true); }
      });
    } else {
      button('act', 'defer until…', 'Defer until a date', 'defer-' + d.num, function () {
        deferOpen = d.num;
        renderCard(cardData, true);
        const i = document.querySelector('[data-fkey="defer-date-' + d.num + '"]');
        if (i) i.focus();
      }, acts);
    }
  } else {
    meta.textContent = d.state === 'deferred' ? 'deferred until ' + d.until : (d.state === 'done' ? 'done' : 'dropped') + (d.date ? ' ' + d.date : '');
    button('act', 'reopen', 'Make the debt open again', 'reopen-' + d.num, function () { setStatus(c, d, 'open'); }, acts);
  }
}

function topicButton(parent, id, labelText) {
  const t = store.byId[id];
  return button('topic-link', '“' + (t ? t.label : labelText || id) + '”', t ? 'Go to topic: ' + t.name : '', null,
    function () { if (store.byId[id]) focusTopic(id); }, parent);
}

function modePill(parent, mode) {
  const pill = h('span', 'mode-pill', parent);
  const s = el('svg', { width: '20', height: '8', 'aria-hidden': 'true' }, pill);
  el('line', { 'class': MODE_CLS[mode][1], x1: '2', y1: '4', x2: '19', y2: '4' }, s);
  pill.appendChild(document.createTextNode(MODE_LONG[mode]));
  return pill;
}

// the topics the current one can still link to
export function fillLinkTargets() {
  const sel = document.getElementById('link-to'), keep = sel.value;
  sel.textContent = '';
  const have = {};
  (cardData && cardData.id === store.cur ? cardData.sees : []).forEach(function (l) { have[l.to] = true; });
  const opt = h('option', null, sel, 'Choose a topic…');
  opt.value = '';
  (store.state ? store.state.topics : []).slice().sort(function (a, b) { return a.label.localeCompare(b.label); }).forEach(function (t) {
    if (t.id === store.cur || have[t.id]) return;
    const o = h('option', null, sel, t.label);
    o.value = t.id;
  });
  if (keep && sel.querySelector('option[value="' + keep + '"]')) sel.value = keep;
}

export function renderCard(c, force) {
  const json = JSON.stringify(c);
  if (!force && json === cardJson && cardFor === c.id) return;
  const focusKey = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.fkey : null;
  let deferVal = null;
  const dv = document.querySelector('input[type="date"][data-fkey]');
  if (dv) deferVal = dv.value;
  cardJson = json; cardData = c; cardFor = c.id; cardSig = c.sig;
  if (deferOpen !== null && !c.debts.some(function (d) { return d.num === deferOpen && d.state === 'open'; })) deferOpen = null;
  document.getElementById('card-msg').hidden = true;
  renderCardHead();
  const about = document.getElementById('c-about');
  about.textContent = c.about || '';
  about.hidden = !c.about;
  about.classList.toggle('is-clamped', !aboutOpen);
  const anyNew = c.conclusions.concat(c.debts, c.notes, c.sees, c.seen_by).some(function (x) { return x.new; });
  const visit = document.getElementById('c-visit');
  const lv = visitTime(c.last_visit);
  visit.textContent = anyNew ? ('“new”: added or changed ' + (lv ? 'since your last visit here, ' + lv
    : 'since this card appeared; you have not visited this topic yet') + '.') : '';
  visit.hidden = !anyNew;

  // debts: open first, then deferred and closed, collapsed
  const open = c.debts.filter(function (d) { return d.state === 'open'; });
  const def = c.debts.filter(function (d) { return d.state === 'deferred'; });
  const closed = c.debts.filter(function (d) { return d.state === 'done' || d.state === 'dropped'; });
  document.getElementById('debts-cnt').textContent = open.length ? open.length + ' open' : '';
  const ul = document.getElementById('debts-open');
  ul.textContent = '';
  if (!open.length) h('li', 'empty', ul, 'No open debts.');
  open.forEach(function (d) { debtItem(ul, c, d); });
  [[def, 'debts-def', 'Deferred'], [closed, 'debts-closed', 'Done and dropped']].forEach(function (g) {
    const box = document.getElementById(g[1] + '-box'), list = document.getElementById(g[1]);
    box.hidden = !g[0].length;
    const nNew = g[0].filter(function (d) { return d.new; }).length;
    document.getElementById(g[1] + '-sum').textContent = g[2] + ' (' + g[0].length + ')' + (nNew ? ', ' + nNew + ' new' : '');
    list.textContent = '';
    g[0].forEach(function (d) { debtItem(list, c, d); });
  });

  // inbox: new notes first, with "mark read" and "make a debt"
  const nNew = c.notes.filter(function (n) { return n.status === 'new'; });
  const nRead = c.notes.filter(function (n) { return n.status !== 'new'; });
  document.getElementById('notes-cnt').textContent = nNew.length ? nNew.length + ' unread' : '';
  const nu = document.getElementById('notes-new');
  nu.textContent = '';
  if (!nNew.length) h('li', 'empty', nu, c.notes.length ? 'No new notes.' : 'No notes from other topics yet.');
  function noteItem(parent, n) {
    const li = itemLi(parent, n);
    const tx = h('div', 'it-text', li);
    h('span', 'it-meta', tx, shortDate(n.date) + ' from');
    if (n.from) topicButton(tx, n.from, n.from_label); else h('span', null, tx, 'an unknown topic');
    tx.appendChild(document.createTextNode(': ' + n.text));
    newMark(tx, n.new);
    const acts = h('div', 'acts', li);
    if (n.status === 'new') button('act', 'mark read', 'Mark the note as read', 'read-' + n.key, function () { call('/api/note/read', { id: c.id, key: n.key }); }, acts);
    button('act', 'make a debt', 'Turn the note into an open debt of this topic', 'todebt-' + n.key, function () {
      call('/api/note/debt', { id: c.id, key: n.key }).then(function (res) { if (res.ok) toast('The note is now a debt'); });
    }, acts);
  }
  nNew.forEach(function (n) { noteItem(nu, n); });
  const rbox = document.getElementById('notes-read-box');
  rbox.hidden = !nRead.length;
  document.getElementById('notes-read-sum').textContent = 'Read (' + nRead.length + ')';
  const ru = document.getElementById('notes-read');
  ru.textContent = '';
  nRead.forEach(function (n) { noteItem(ru, n); });

  // conclusions
  document.getElementById('concl-cnt').textContent = c.conclusions.length ? String(c.conclusions.length) : '';
  const cu = document.getElementById('concl');
  cu.textContent = '';
  if (!c.conclusions.length) h('li', 'empty', cu, 'No conclusions yet.');
  c.conclusions.forEach(function (x) {
    const li = itemLi(cu, x);
    const tx = h('div', 'it-text', li);
    if (x.date) h('span', 'it-meta', tx, shortDate(x.date));
    tx.appendChild(document.createTextNode(x.text));
    newMark(tx, x.new);
  });

  // what this topic sees: the mode is a three-way switch, the link can be removed
  const su = document.getElementById('sees');
  su.textContent = '';
  if (!c.sees.length) h('li', 'empty', su, 'This topic sees no other topics.');
  c.sees.forEach(function (l) {
    const li = itemLi(su, l, 'lk');
    h('span', 'swatch ' + famClass(l.family), li);
    topicButton(li, l.to, l.label);
    const seg = h('span', 'seg', li);
    seg.setAttribute('role', 'group');
    seg.setAttribute('aria-label', 'What this topic sees in “' + l.label + '”');
    MODES.forEach(function (m) {
      const b = button(null, MODE_SHORT[m], MODE_LONG[m], 'mode-' + l.to + '-' + m, function () {
        if (m !== l.mode) call('/api/link/set', { from: c.id, to: l.to, mode: m }).then(function (res) { if (res.ok) { toast('Now ' + MODE_LONG[m] + ' in “' + l.label + '”'); loadCard(); } });
      }, seg);
      b.setAttribute('aria-pressed', String(m === l.mode));
    });
    button('x', '×', 'Remove the link: this topic stops seeing “' + l.label + '”', 'unlink-' + l.to, function () {
      call('/api/link/remove', { from: c.id, to: l.to }).then(function (res) { if (res.ok) { toast('Link to “' + l.label + '” removed'); loadCard(); } });
    }, li);
    newMark(li, l.new);
  });
  fillLinkTargets();

  const bu = document.getElementById('seenby');
  bu.textContent = '';
  if (!c.seen_by.length) h('li', 'empty', bu, 'No topic looks at this one.');
  c.seen_by.forEach(function (l) {
    const li = itemLi(bu, l, 'lk');
    h('span', 'swatch ' + famClass(l.family), li);
    topicButton(li, l.from, l.label);
    modePill(li, l.mode);
    newMark(li, l.new);
  });

  if (focusKey) {
    const f = document.querySelector('[data-fkey="' + focusKey + '"]');
    if (f) { if (deferVal && f.type === 'date') f.value = deferVal; f.focus(); }
  } else if (deferVal) {
    const di = document.querySelector('input[type="date"][data-fkey]');
    if (di) di.value = deferVal;
  }
}

document.getElementById('c-about').addEventListener('click', function () {
  aboutOpen = !aboutOpen;
  this.classList.toggle('is-clamped', !aboutOpen);
});

function quickAdd(formId, inputId, path, done) {
  document.getElementById(formId).addEventListener('submit', function (e) {
    e.preventDefault();
    const inp = document.getElementById(inputId), text = inp.value.trim();
    if (!text) { inp.focus(); return; }
    call(path, { id: store.cur, text: text }).then(function (res) { if (res.ok) { inp.value = ''; toast(done); } });
  });
}
quickAdd('debt-add', 'debt-text', '/api/debt/add', 'Debt added');
quickAdd('concl-add', 'concl-text', '/api/conclusion/add', 'Conclusion recorded');
document.getElementById('link-add').addEventListener('submit', function (e) {
  e.preventDefault();
  const to = document.getElementById('link-to').value, mode = document.getElementById('link-mode').value;
  if (!to) { toast('Choose a topic'); document.getElementById('link-to').focus(); return; }
  call('/api/link/set', { from: store.cur, to: to, mode: mode }).then(function (res) {
    if (res.ok) { toast('Link added'); document.getElementById('link-to').value = ''; loadCard(); }
  });
});
