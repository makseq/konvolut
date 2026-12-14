// The search (Ctrl+F on the map or in the terminal): keywords in the conversations of the map (server.py, GET
// /api/search, which reads what the Conversation tabs show). It looks in the owner's questions of all topics or of
// the current topic only, and with its checkbox in the agent's answers too; the browser remembers both choices. It
// searches as you type, a moment after the last change, and shows only the answer of the latest request. A row
// opens in place with the whole question and answer (GET /api/message); "Go to topic" makes its topic current as a
// click on its dot does.
// Like the new-topic dialog it stays drawn while closed, so the query and the results are still there at the next
// opening (and the search runs again then; the rows are folded again, so none shows a message loaded before), and
// closing gives the keyboard back to where it was: the terminal, or the element of the page that had it. While it
// is open the page's other keys do nothing (keys.js), the new-topic form does not open (NewTopicDialog.js), and a
// request of the terminal is not taken (api.js).
// Keys: Esc closes; Down in the field goes to the first row, Down and Up move between the rows, Up on the first row
// goes back to the field; Ctrl+F puts the keyboard back into the field with its text selected; Tab and Shift+Tab go
// round the dialog's controls and never reach the page behind it.
import { html, useState, useEffect, useLayoutEffect, useRef } from '../lib.js';
import { store, setState } from '../store.js';
import { dateTime } from '../dates.js';
import { queryText, queryWords, pieces } from '../search.js';
import { msgNumber } from './HistoryPanel.js';
import { colorClass } from './MapCanvas.js';
import { embedded, keyboardInTerminal, focusTerminal, pickTopic } from './TerminalPane.js';

const SCOPE_KEY = 'konvolut.searchScope', ANSWERS_KEY = 'konvolut.searchAnswers';
const DELAY = 200;          // ms after the last change of the query or the options before it is searched
const dialog = { current: null }, field = { current: null }, list = { current: null };
let back = null;            // where the keyboard goes back to when the dialog closes
let backTerm = false;       // ... or the terminal, when the dialog was opened from there
let reqN = 0;               // the number of the latest search: only its answer is shown
let ranN = 0;               // the opening (store.searchN) the last change was seen in

function load(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
function save(key, value) { try { localStorage.setItem(key, value); } catch (e) {} }

function focusField() {
  const f = field.current;
  if (f) { f.focus(); f.select(); }
}

// Ctrl+F: the search opens, or, open already, gives the keyboard to its field. Not while the new-topic form is open,
// nor before the page has the server's state (as openNew). Returns whether it took the key.
export function openSearch() {
  if (!store.live || store.oldServer || store.newOpen || store.delOpen) return false;
  if (store.searchOpen) { focusField(); return true; }
  backTerm = keyboardInTerminal();
  back = document.activeElement;
  setState({ searchOpen: true, searchN: store.searchN + 1 });
  return true;
}

// stay: the keyboard is not given back (Go to topic moves it itself)
export function closeSearch(stay) {
  if (!store.searchOpen) return;
  setState({ searchOpen: false });
  if (stay === true) return;
  if (backTerm) focusTerminal();
  else if (back && back.focus) back.focus();
}

// Tab and Shift+Tab while the dialog is open (keys.js): from its last control to its first, from the first to the
// last, and from outside it (after a click on its text) into it, so the keyboard never reaches the page behind
export function tabInside(e, box) {
  const d = box || dialog.current;         // another modal dialog (DeleteDialog.js) keeps Tab inside itself too
  const all = d ? Array.from(d.querySelectorAll('input, button, [tabindex="0"]')) : [];
  if (!all.length) return;
  const first = all[0], last = all[all.length - 1], at = document.activeElement;
  let to = null;
  if (!d.contains(at)) to = e.shiftKey ? last : first;
  else if (at === (e.shiftKey ? first : last)) to = e.shiftKey ? last : first;
  if (!to) return;
  e.preventDefault();
  to.focus();
}

// as a click on the topic's dot: it becomes current and, with the terminal in the window, its terminal gets the
// keyboard; with kitty the keyboard goes back to where it was
function goTo(id) {
  closeSearch(embedded());
  pickTopic(id);
}

function marked(text, words) {
  return pieces(text, words).map(function (p, i) { return p.hit ? html`<mark key=${i}>${p.text}</mark>` : p.text; });
}

function TextBlock({ who, text, words }) {
  return html`
    <div className="msg-who">${who}</div>
    <div className=${text ? 'msg-text' : 'msg-text is-none'} tabIndex="0">${text ? marked(text, words)
      : 'Nothing recorded.'}</div>`;
}

// a message found: the topic, its number as the Conversation tab names it, the date, whose words matched and the
// part round them; a click (or Enter) opens the whole message under it, loaded anew, a second click folds it
function Row({ h, words, labels }) {
  const [open, setOpen] = useState(false);
  const [full, setFull] = useState(null);     // {message} or {error}, once loaded
  const asked = useRef(0);                    // the number of the row's latest click: only its answer is shown
  const t = store.byId[h.topic] || { label: h.topic, family: null, color: null };
  const num = msgNumber(h, labels), date = dateTime(h.ts);
  function toggle() {
    const n = ++asked.current;
    setOpen(!open);
    if (open) return;
    setFull(null);
    fetch('/api/message?id=' + encodeURIComponent(h.topic) + '&msg=' + encodeURIComponent(h.msg), { cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (res) {
        if (!res.ok) throw new Error(res.message || 'error');
        if (n === asked.current) setFull({ message: res.message });
      })
      .catch(function (e) { if (n === asked.current) setFull({ error: e.message }); });
  }
  let body = null;
  if (open) {
    const m = full && full.message;
    body = html`<div className="sr-body">
      ${m ? html`
        <${TextBlock} who=${m.summary ? 'Automatic summary (written by the program, not by the user)' : 'User'}
          text=${m.user} words=${words} />
        <${TextBlock} who="Agent's answer" text=${m.asst} words=${words} />`
        : html`<p className="sr-note">${full ? 'Could not load the message: ' + full.error : 'loading…'}</p>`}
      ${h.topic !== store.cur && store.byId[h.topic] ? html`<div className="sr-acts">
        <button type="button" className="act" onClick=${function () { goTo(h.topic); }}>${'Go to topic “' + t.label + '”'}</button>
      </div>` : null}
    </div>`;
  }
  return html`<li className=${'sr' + (open ? ' is-open' : '')}>
    <button type="button" className="sr-head" aria-expanded=${String(open)} onClick=${toggle}>
      <span className="sr-line">
        <span className=${'sr-topic ' + colorClass(t)}><span className="sr-dot"></span>${t.label}</span>
        <span className="sr-num" title=${num[1]}>${num[0]}</span>
        <span className="sr-date" title=${date[1]}>${date[0]}</span>
        <span className="sr-who">${h.part === 'user' ? 'You' : 'Agent'}</span>
      </span>
      <span className="sr-snip">${marked(h.snippet, words)}</span>
    </button>
    ${body}
  </li>`;
}

// Down and Up between the field and the rows (the radio buttons keep their arrows, an open message's text its own)
function onKey(e) {
  if ((e.key !== 'ArrowDown' && e.key !== 'ArrowUp') || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;
  const heads = list.current ? Array.from(list.current.querySelectorAll('.sr-head')) : [];
  const down = e.key === 'ArrowDown', i = heads.indexOf(e.target);
  let to;
  if (e.target === field.current) to = down ? heads[0] : null;
  else if (i >= 0) to = down ? heads[i + 1] : (i === 0 ? field.current : heads[i - 1]);
  else return;
  e.preventDefault();
  if (to) to.focus();
}

function plural(n, word) { return n + ' ' + word + (n === 1 ? '' : 's'); }

function statusLine(st) {
  if (st.error) return st.error;
  if (st.short) return 'Type a word of two or more characters';
  const r = st.res;
  if (!r) return '';
  if (!r.total) return 'No messages found';
  return plural(r.total, 'message') + ' in ' + plural(r.topics, 'topic') + (r.hits.length < r.total
    ? '; showing the newest ' + r.hits.length + ' of ' + r.total + ': add a word to narrow it' : '');
}

export function SearchDialog() {
  const [q, setQ] = useState('');
  const [scope, setScope] = useState(load(SCOPE_KEY) === 'topic' ? 'topic' : 'all');
  const [answers, setAnswers] = useState(load(ANSWERS_KEY) === '1');
  const [st, setSt] = useState({ short: true });   // {short}, {res}: the answer shown, or {error}: the line to show
  const cur = store.byId[store.cur];
  const topicId = scope === 'topic' ? store.cur : null;

  useLayoutEffect(function () {             // each opening: the keyboard in the field, its text selected
    if (store.searchN) focusField();
  }, [store.searchN]);

  useEffect(function () {
    if (!store.searchOpen) return undefined;
    const n = ++reqN, ws = queryWords(q), now = ranN !== store.searchN;   // just opened: at once
    ranN = store.searchN;
    if (!ws.length) { setSt({ short: true }); return undefined; }
    const url = '/api/search?q=' + encodeURIComponent(queryText(q)) +
      (topicId === null ? '&all=1' : '&id=' + encodeURIComponent(topicId)) + (answers ? '&answers=1' : '');
    const timer = setTimeout(function () {
      fetch(url, { cache: 'no-store' })
        .then(function (r) { return r.json(); })
        .then(function (res) {
          if (n !== reqN) return;
          // a query the server did not search (it counts an emoji as one character, the page as two) shows the
          // hint as one the page found too short; a map server older than the page has no search (the page was
          // reloaded after an update, the server not restarted)
          if (res.ok) setSt(res.short ? { short: true } : { res: res });
          else if (res.message === 'not found') setSt({ error: 'The search works once the map is restarted.' });
          else setSt({ error: 'Could not search: ' + (res.message || 'error') });
        })
        .catch(function () { if (n === reqN) setSt({ error: 'The map server is not responding.' }); });
    }, now ? 0 : DELAY);
    return function () { clearTimeout(timer); };
  }, [store.searchOpen, store.searchN, q, topicId, answers]);

  function pickScope(s) { setScope(s); save(SCOPE_KEY, s); }
  function pickAnswers(e) { setAnswers(e.currentTarget.checked); save(ANSWERS_KEY, e.currentTarget.checked ? '1' : '0'); }
  const res = st.res;
  return html`<div className="modal" id="sd" hidden=${!store.searchOpen} onMouseDown=${function (e) { if (e.target === e.currentTarget) closeSearch(); }}>
    <div className="dlg is-search" role="dialog" aria-modal="true" aria-labelledby="sd-title" ref=${dialog} onKeyDown=${onKey}>
      <h2 id="sd-title">Search the conversations</h2>
      <input type="text" id="sd-q" ref=${field} value=${q} autoComplete="off" spellCheck="false"
        placeholder="Words to find, in any order" aria-label="Words to find" aria-describedby="sd-status"
        onInput=${function (e) { setQ(e.currentTarget.value); }} />
      <div className="sd-opts">
        <span className="sd-in" role="radiogroup" aria-labelledby="sd-in">
          <span id="sd-in">Search in</span>
          <label><input type="radio" name="sd-scope" checked=${scope === 'all'} onChange=${function () { pickScope('all'); }} /> All topics</label>
          <label><input type="radio" name="sd-scope" checked=${scope === 'topic'} onChange=${function () { pickScope('topic'); }} />
            ${' This topic' + (cur ? ' “' + cur.label + '”' : '')}</label>
        </span>
        <label><input type="checkbox" id="sd-answers" checked=${answers} onChange=${pickAnswers} /> Also in the agent's answers</label>
      </div>
      <p className=${st.error ? 'sd-status is-bad' : 'sd-status'} id="sd-status" role="status">${statusLine(st)}</p>
      <ol className="sr-list" id="sr-list" ref=${list} aria-label="Messages found, the newest first">
        ${res ? res.hits.map(function (h) {
          // the opening is part of the key: every opening starts with the rows folded and nothing loaded
          return html`<${Row} key=${store.searchN + '\n' + h.topic + '\n' + h.msg} h=${h} words=${res.words}
            labels=${res.session_labels || {}} />`;
        }) : null}
      </ol>
      <p className="sd-keys">Down, Up: through the results; Enter: open one; Esc: close</p>
    </div>
  </div>`;
}
