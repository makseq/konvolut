// The conversation panel: only the current topic's messages, over the map and the card.
import { store } from './store.js';
import { h } from './dom.js';
import { dateTime } from './dates.js';
import { focusTopic } from './api.js';

const hist = document.getElementById('hist');
const histBtn = document.getElementById('hist-btn');
const histList = document.getElementById('h-list');
let histShown = null, histReq = 0;
let histLabels = {};        // names of earlier sessions, from the server: {key: {short, title}}, {n} = message number

function msgNumber(r) {     // [label, tooltip] of a message's number
  const sl = histLabels[r.session];
  if (sl && sl.short) return [String(sl.short).replace('{n}', r.num), String(sl.title || '').replace('{n}', r.num)];
  if (r.session === 'new') return ['new #' + r.num, 'message ' + r.num + ' of this topic\'s own session'];
  return ['#' + r.num, 'message ' + r.num + ' of the main session'];
}

function textBlock(parent, who, text) {
  h('div', 'msg-who', parent, who);
  const box = h('div', 'msg-text', parent);
  box.tabIndex = 0;
  if (text) box.textContent = text;
  else { box.textContent = 'Nothing recorded.'; box.classList.add('is-none'); }
}

function topicMark(parent, prefix, id) {
  const t = store.byId[id];
  const mark = h('span', 'mark', parent);
  mark.appendChild(document.createTextNode(prefix + ' '));
  const b = h('button', 'mark-link', mark, '“' + t.label + '”');
  b.type = 'button';
  b.title = 'Go to topic: ' + t.name;
  b.addEventListener('click', function () { focusTopic(id); });
}

function msgItem(r) {
  const li = h('li', 'msg' + (r.summary ? ' is-summary' : ''), histList);
  const head = h('button', 'msg-head', li);
  head.type = 'button';
  head.setAttribute('aria-expanded', 'false');
  const num = msgNumber(r), date = dateTime(r.ts);
  h('span', 'msg-num', head, num[0]).title = num[1];
  h('span', 'msg-date', head, date[0]).title = date[1];
  h('span', 'msg-gist', head, r.gist || (r.summary ? 'Automatic summary of an earlier part of the conversation' : '(no description)'));
  const marks = h('div', 'msg-marks', li);
  if (r.summary) {
    h('span', 'mark', marks, 'automatic summary').title =
      'Not the user\'s words: the program summarised the earlier part of the conversation by itself when it grew too long';
  }
  if (r.other && store.byId[r.other]) topicMark(marks, r.own ? 'also belongs to' : 'main topic of this message:', r.other);
  if (r.unsure) h('span', 'mark is-unsure', marks, 'topic uncertain').title = 'The AI was not sure which topic this message belongs to';
  let body = null;
  head.addEventListener('click', function () {
    const isOpen = li.classList.toggle('is-open');
    head.setAttribute('aria-expanded', String(isOpen));
    if (isOpen && !body) {           // build the long texts only when asked
      body = h('div', 'msg-body', li);
      textBlock(body, r.summary ? 'Automatic summary (written by the program, not by the user)' : 'User', r.user);
      textBlock(body, 'Agent\'s answer', r.asst);
    }
    if (body) body.hidden = !isOpen;
  });
}

function showHistory(id, res) {
  const t = store.byId[id], msgs = res.messages || [], fresh = res.new_work || [];
  histShown = id;
  histLabels = res.session_labels || {};
  document.getElementById('h-title').textContent = 'Conversation of “' + t.label + '”';
  const own = msgs.filter(function (r) { return r.own; }).length;
  document.getElementById('h-sub').textContent = 'Earlier messages: ' + msgs.length + ' (' + own + ' of its own, ' + (msgs.length - own) +
    ' from neighbouring topics); new in the topic\'s session: ' + fresh.length + '. Click a row to read the message and the answer in full. ' +
    'The earlier messages were sorted into topics by an AI, which can be wrong.';
  histList.textContent = '';
  histList.scrollTop = 0;
  if (!msgs.length) h('li', 'h-empty', histList, 'This topic has no earlier messages.');
  msgs.forEach(msgItem);
  const dv = h('li', 'h-divider', histList, 'New work in this topic');
  h('span', null, dv, fresh.length ? 'Messages of this topic\'s own session: what you wrote and how the agent\'s answer ended.'
    : 'No messages in this topic\'s own session yet.');
  fresh.forEach(msgItem);
}

function loadHistory() {
  const id = store.cur, req = ++histReq;
  histShown = id;
  document.getElementById('h-title').textContent = 'Conversation of “' + store.byId[id].label + '”';
  document.getElementById('h-sub').textContent = 'loading…';
  histList.textContent = '';
  fetch('/api/history?id=' + encodeURIComponent(id), { cache: 'no-store' })
    .then(function (r) { return r.json(); })
    .then(function (res) {
      if (!res.ok) throw new Error(res.message || 'error');
      if (store.histOpen && store.cur === id && req === histReq) showHistory(id, res);
    })
    .catch(function (e) {
      if (histShown === id) document.getElementById('h-sub').textContent = 'Could not load the conversation: ' + e.message;
    });
}

// the panel follows the current topic
export function refreshHistory() {
  if (store.histOpen && histShown !== store.cur) loadHistory();
}

function openHistory() {
  if (!store.state || store.histOpen) return;
  store.histOpen = true;
  hist.hidden = false;
  histBtn.setAttribute('aria-expanded', 'true');
  loadHistory();
  histList.focus();
}

export function closeHistory() {
  if (!store.histOpen) return;
  store.histOpen = false;
  histShown = null;
  hist.hidden = true;
  histBtn.setAttribute('aria-expanded', 'false');
  histBtn.focus();
}

histBtn.addEventListener('click', function () { if (store.histOpen) closeHistory(); else openHistory(); });
document.getElementById('h-close').addEventListener('click', closeHistory);
