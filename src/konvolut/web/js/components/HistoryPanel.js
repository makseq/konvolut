// The conversation panel: only the current topic's messages, over the map and the card. It is loaded
// when it opens and when the current topic changes while it is open.
import { html, useState, useRef, useLayoutEffect } from '../lib.js';
import { store, setState } from '../store.js';
import { dateTime } from '../dates.js';
import { focusTopic, historyShown, loadHistory } from '../api.js';

export const histBtnRef = { current: null };   // the "Conversation" button of the card: the focus goes back to it
let focusList = false;                         // the list takes the focus once the panel shows

export function openHistory() {
  if (!store.live || store.histOpen) return;
  setState({ histOpen: true });
  loadHistory();
  focusList = true;
}

export function closeHistory() {
  if (!store.histOpen) return;
  setState({ histOpen: false, hist: null });
  if (histBtnRef.current) histBtnRef.current.focus();
}

export function toggleHistory() {
  if (store.histOpen) closeHistory(); else openHistory();
}

function msgNumber(r, labels) {     // [label, tooltip] of a message's number; labels: names of earlier sessions
  const sl = labels[r.session];
  if (sl && sl.short) return [String(sl.short).replace('{n}', r.num), String(sl.title || '').replace('{n}', r.num)];
  if (r.session === 'new') return ['new #' + r.num, 'message ' + r.num + ' of this topic\'s own session'];
  return ['#' + r.num, 'message ' + r.num + ' of the main session'];
}

function TextBlock({ who, text }) {
  return html`
    <div className="msg-who">${who}</div>
    <div className=${text ? 'msg-text' : 'msg-text is-none'} tabIndex="0">${text || 'Nothing recorded.'}</div>`;
}

function TopicMark({ prefix, id }) {
  const t = store.byId[id];
  return html`<span className="mark">${prefix + ' '}<button type="button" className="mark-link" title=${'Go to topic: ' + t.name}
    onClick=${function () { focusTopic(id); }}>${'“' + t.label + '”'}</button></span>`;
}

function Msg({ r, labels }) {
  const [open, setOpen] = useState(false);
  const [built, setBuilt] = useState(false);   // the long texts are drawn only once asked for
  const num = msgNumber(r, labels), date = dateTime(r.ts);
  function toggle() {
    setOpen(!open);
    if (!open) setBuilt(true);
  }
  return html`<li className=${'msg' + (r.summary ? ' is-summary' : '') + (open ? ' is-open' : '')}>
    <button type="button" className="msg-head" aria-expanded=${String(open)} onClick=${toggle}>
      <span className="msg-num" title=${num[1]}>${num[0]}</span>
      <span className="msg-date" title=${date[1]}>${date[0]}</span>
      <span className="msg-gist">${r.gist || (r.summary ? 'Automatic summary of an earlier part of the conversation' : '(no description)')}</span>
    </button>
    <div className="msg-marks">
      ${r.summary ? html`<span className="mark" title="Not the user's words: the program summarised the earlier part of the conversation by itself when it grew too long">automatic summary</span>` : null}
      ${r.other && store.byId[r.other] ? html`<${TopicMark} prefix=${r.own ? 'also belongs to' : 'main topic of this message:'} id=${r.other} />` : null}
      ${r.unsure ? html`<span className="mark is-unsure" title="The AI was not sure which topic this message belongs to">topic uncertain</span>` : null}
    </div>
    ${built ? html`<div className="msg-body" hidden=${!open}>
      <${TextBlock} who=${r.summary ? 'Automatic summary (written by the program, not by the user)' : 'User'} text=${r.user} />
      <${TextBlock} who="Agent's answer" text=${r.asst} />
    </div>` : null}
  </li>`;
}

function Messages({ res }) {
  const msgs = res.messages || [], fresh = res.new_work || [], labels = res.session_labels || {};
  return html`
    ${msgs.length ? null : html`<li className="h-empty">This topic has no earlier messages.</li>`}
    ${msgs.map(function (r, i) { return html`<${Msg} key=${'p' + i} r=${r} labels=${labels} />`; })}
    <li className="h-divider">New work in this topic<span>${fresh.length ? 'Messages of this topic\'s own session: what you wrote and how the agent\'s answer ended.'
      : 'No messages in this topic\'s own session yet.'}</span></li>
    ${fresh.map(function (r, i) { return html`<${Msg} key=${'n' + i} r=${r} labels=${labels} />`; })}`;
}

export function HistoryPanel() {
  const list = useRef(null);
  const h = store.hist, t = h ? store.byId[h.id] : null;
  // the panel follows the current topic
  useLayoutEffect(function () {
    if (store.histOpen && store.byId[store.cur] && historyShown() !== store.cur) loadHistory();
  });
  useLayoutEffect(function () {
    if (focusList && store.histOpen) { focusList = false; list.current.focus(); }
  });
  useLayoutEffect(function () { list.current.scrollTop = 0; }, [h && h.res]);

  let title = 'Conversation', sub = '';
  if (h) {
    title = 'Conversation of “' + (t ? t.label : h.id) + '”';
    if (h.error) sub = 'Could not load the conversation: ' + h.error;
    else if (!h.res) sub = 'loading…';
    else {
      const msgs = h.res.messages || [], fresh = h.res.new_work || [];
      const own = msgs.filter(function (r) { return r.own; }).length;
      sub = 'Earlier messages: ' + msgs.length + ' (' + own + ' of its own, ' + (msgs.length - own) +
        ' from neighbouring topics); new in the topic\'s session: ' + fresh.length + '. Click a row to read the message and the answer in full. ' +
        'The earlier messages were sorted into topics by an AI, which can be wrong.';
    }
  }
  return html`<section className="hist" id="hist" role="dialog" aria-labelledby="h-title" hidden=${!store.histOpen}>
    <div className="h-head">
      <div className="h-titles">
        <h2 className="h-title" id="h-title">${title}</h2>
        <p className="h-sub" id="h-sub">${sub}</p>
      </div>
      <button type="button" className="h-close" id="h-close" title="Close (Esc)" onClick=${closeHistory}>Close</button>
    </div>
    <ol className="h-list" id="h-list" tabIndex="0" aria-label="Messages of the topic in time order" ref=${list}>
      ${h && h.res ? html`<${Messages} key=${h.req} res=${h.res} />` : null}
    </ol>
  </section>`;
}
