// The Conversation tab of the card: only the current topic's messages. They are loaded when the tab is
// entered (also when the page opens with it selected), when the current topic changes while it is
// selected, and by its Refresh button. The list is part of the card and scrolls with it.
import { html, useState, useLayoutEffect } from '../lib.js';
import { store } from '../store.js';
import { dateTime } from '../dates.js';
import { focusTopic, historyShown, loadHistory } from '../api.js';
import { icon } from '../icons.js';

const ARROWS = { ArrowUp: true, ArrowDown: true, ArrowLeft: true, ArrowRight: true };

// Keys inside the tab: the arrows read and scroll the conversation (the browser scrolls the card) and never
// switch topics; Esc puts the keyboard on the tab's button.
export function onConversationKey(e) {
  if (e.key === 'Escape') {
    e.preventDefault();
    document.getElementById('tab-conversation').focus();
  } else if (ARROWS[e.key] && !e.ctrlKey && !e.altKey && !e.metaKey) {
    e.stopPropagation();
  }
}

// [label, tooltip] of a message's number; labels: names of earlier sessions (the search's rows name them so too)
export function msgNumber(r, labels) {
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
  const h = store.hist;
  // the tab follows the current topic; nothing here moves the keyboard (a tab restored at page load must
  // not take it from the terminal)
  useLayoutEffect(function () {
    if (store.tab === 'conversation' && store.byId[store.cur] && historyShown() !== store.cur) loadHistory();
  });

  let sub = '';
  if (h) {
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
  // the messages are keyed by the topic: a refresh keeps the ones that are open, another topic starts closed
  return html`<div className="h-head">
      <p className="h-sub" id="h-sub">${sub}</p>
      <button type="button" className="act" id="h-refresh" title="Load the conversation of this topic again"
        onClick=${function () { loadHistory(); }}>${icon('refresh')}Refresh</button>
    </div>
    <ol className="h-list" id="h-list" tabIndex="0" aria-label="Messages of the topic in time order">
      ${h && h.res ? html`<${Messages} key=${h.id} res=${h.res} />` : null}
    </ol>`;
}
