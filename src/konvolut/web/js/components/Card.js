// The card of the current topic: its head, and under it four tabs: Debts (the inbox on the left, the
// debts on the right), Conclusions, Conversation (HistoryPanel.js) and Settings (the links both ways, the
// topic's colour and its description). The panels of all tabs stay drawn; the ones not selected are only hidden.
//
// What the owner is typing or choosing lives in the components (useState), not in the card data, so a
// redraw of the card (a poll, an answer) never touches it: the quick-add fields and the link form keep
// their text across topic and tab changes too (they are never rebuilt); only the "defer until" picker is
// closed when another topic's card is shown, and the lists of the link form's choosers when the topic or the
// tab changes.
//
// Every list of items is drawn newest first (order.js): notes and conclusions by their stamp, debts by number; the
// card file keeps its own order. The quick-add field stays above its list.
//
// A topic chosen on the page is current at once, its card comes a moment later. Until then the lists of
// the card on screen, the previous topic's, stay visible but dimmed and inert (no clicks, no keys), so none
// of their buttons acts on the topic that was left; the forms already work on the new topic.
import { html, useState, useRef, useEffect, useLayoutEffect, useMemo } from '../lib.js';
import { store, setState, TABS, TAB_KEY } from '../store.js';
import { MODES, MODE_SHORT, MODE_LONG, COLOR_NAMES } from '../constants.js';
import { visitTime, addDays } from '../dates.js';
import { call, focusTopic, loadCard } from '../api.js';
import { askView } from '../view.js';
import { icon } from '../icons.js';
import { splitRich } from '../rich.js';
import { byStampNewestFirst, byNumberNewestFirst } from '../order.js';
import { colorClass } from './MapCanvas.js';
import { toast } from './Toast.js';
import { HistoryPanel, onConversationKey } from './HistoryPanel.js';
import { TopicChooser, ModeChooser, ModeLine } from './Choosers.js';

// A focused control whose row moves to another list (a debt marked done, a note marked read) is a new
// element after the redraw. rememberFocus() notes, before a new card is applied, the control's key
// (data-fkey), its row's key (data-ikey), the topic of the card on screen and the selected tab. Once the new
// card of that same topic is drawn and the tab is still selected, the focus goes to the control with the
// same key in that tab, else to the first control of the same row (a reopened debt); when that control
// is in a folded group ("Done and dropped", "Read"), to the group's summary instead.
let keepFocus = null;

export function rememberFocus() {
  const a = document.activeElement, key = a && a.dataset ? a.dataset.fkey : null;
  const row = key ? a.closest('[data-ikey]') : null;
  keepFocus = key ? { key: key, row: row ? row.dataset.ikey : null, topic: store.card ? store.card.id : null, tab: store.tab } : null;
}

// the lists of a card that is not the current topic's: see the top of this file
function busy(c) {
  const stale = !!c && c.id !== store.cur;
  return { inert: stale, 'aria-busy': String(stale) };
}

function NewMark({ on }) {
  return on ? html`<span className="new-mark" title="Added or changed since you last left this topic">new</span>` : null;
}

// the text of an item, its file paths and `code` set apart (rich.js); worked out again only when the text changes
function Rich({ text }) {
  const pieces = useMemo(function () { return splitRich(text); }, [text]);
  return pieces.map(function (p, i) { return p.code ? html`<code key=${i} className="path">${p.text}</code>` : p.text; });
}

function itemCls(it, extra) {
  return 'it' + (it.new ? ' is-new' : '') + (extra ? ' ' + extra : '');
}

// a topic's short name that takes the owner to it: the sender of a note, a linked topic
function TopicButton({ id, label }) {
  const t = store.byId[id];
  return html`<button type="button" className="topic-link" title=${t ? 'Go to topic: ' + t.name : undefined}
    onClick=${function () { if (store.byId[id]) focusTopic(id); }}>${t ? t.label : label || id}</button>`;
}

// a button of an item (done, drop, mark read...): its icon (icons.js), if it has one, before its word
function Act({ cls, title, fkey, ico, onClick, children }) {
  return html`<button type="button" className=${cls || 'act'} title=${title || undefined} data-fkey=${fkey} onClick=${onClick}>${ico ? icon(ico) : null}${children}</button>`;
}

// a quick-add field (new debt, new conclusion): a successful answer clears it only if it was not edited
// since the request was sent, so the next text the owner has started typing stays
function QuickAdd({ formId, inputId, path, done, placeholder, label }) {
  const [text, setText] = useState('');
  const edits = useRef(0), input = useRef(null);
  function submit(e) {
    e.preventDefault();
    const v = text.trim();
    if (!v) { input.current.focus(); return; }
    const sent = edits.current;
    call(path, { id: store.cur, text: v }).then(function (res) {
      if (res.ok) {
        if (edits.current === sent) setText('');
        toast(done);
      }
    });
  }
  return html`<form className="qadd" id=${formId} autoComplete="off" onSubmit=${submit}>
    <input type="text" id=${inputId} placeholder=${placeholder} aria-label=${label} ref=${input} value=${text}
      onInput=${function (e) { edits.current++; setText(e.currentTarget.value); }} />
    <button type="submit" className="act">${icon('plus')}Add</button>
  </form>`;
}

/* ---------- debts ---------- */

function Debts({ c }) {
  const [defer, setDefer] = useState(null);   // the open "defer until" picker: {id: topic of the card, num, date}
  const dateRef = useRef(null), focusDate = useRef(false);
  const all = c ? byNumberNewestFirst(c.debts) : [];
  const open = all.filter(function (d) { return d.state === 'open'; });
  const def = all.filter(function (d) { return d.state === 'deferred'; });
  const closed = all.filter(function (d) { return d.state === 'done' || d.state === 'dropped'; });
  // the picker belongs to an open debt of the card shown; another topic's card or a debt that is no longer
  // open closes it
  const deferNum = defer && c && defer.id === c.id && open.some(function (d) { return d.num === defer.num; }) ? defer.num : null;
  useEffect(function () { if (defer && deferNum === null) setDefer(null); });
  useLayoutEffect(function () {
    if (focusDate.current && dateRef.current) { focusDate.current = false; dateRef.current.focus(); }
  });

  function setStatus(d, status, until) {
    const body = { id: c.id, num: d.num, status: status };
    if (until) body.until = until;
    return call('/api/debt/status', body).then(function (res) {
      if (res.ok) {
        setDefer(null);
        toast('Debt [' + d.num + ']: ' + { done: 'done', dropped: 'dropped', deferred: 'deferred until ' + until, open: 'open again' }[status]);
      }
    });
  }

  // An item is a quiet head line, the text and the buttons. The head: the number, then the stamp as stored (when
  // the debt was written or last changed its status: a deferral whose date has passed changes nothing in the
  // file, so it is not an "open since") or the words of its status, and "new".
  function debtItem(d) {
    let meta, stamp, acts;
    if (d.state === 'open') {
      if (d.status === 'deferred') meta = 'was deferred until ' + d.until + ', the date has passed';
      else { meta = d.date; stamp = !!d.date; }
      const picker = deferNum === d.num ? [
        html`<input type="date" min=${addDays(c.today, 1)} value=${defer.date} data-fkey=${'defer-date-' + d.num} aria-label="Defer until" ref=${dateRef}
          onInput=${function (e) { const v = e.currentTarget.value; setDefer(function (x) { return x && Object.assign({}, x, { date: v }); }); }}
          onKeyDown=${function (e) {
            if (e.key === 'Enter') { e.preventDefault(); setStatus(d, 'deferred', e.currentTarget.value); }
            if (e.key === 'Escape') { e.stopPropagation(); setDefer(null); }
          }} />`,
        html`<${Act} cls="act is-primary" title="Defer until the chosen date" fkey=${'defer-ok-' + d.num}
          onClick=${function () { if (!defer.date) { toast('Pick a date'); return; } setStatus(d, 'deferred', defer.date); }}>defer<//>`,
        html`<${Act} fkey=${'defer-cancel-' + d.num} onClick=${function () { setDefer(null); }}>cancel<//>`,
      ] : html`<${Act} title="Defer until a date" fkey=${'defer-' + d.num} ico="clock"
          onClick=${function () { focusDate.current = true; setDefer({ id: c.id, num: d.num, date: addDays(c.today, 7) }); }}>defer until…<//>`;
      acts = [
        html`<${Act} title="Mark the debt as done" fkey=${'done-' + d.num} ico="check" onClick=${function () { setStatus(d, 'done'); }}>done<//>`,
        html`<${Act} title="No longer needed: mark it as dropped" fkey=${'drop-' + d.num} ico="x" onClick=${function () { setStatus(d, 'dropped'); }}>drop<//>`,
        picker,
      ];
    } else {
      meta = d.state === 'deferred' ? 'deferred until ' + d.until : (d.state === 'done' ? 'done' : 'dropped') + (d.date ? ' ' + d.date : '');
      stamp = d.state !== 'deferred' && !!d.date;
      acts = html`<${Act} title="Make the debt open again" fkey=${'reopen-' + d.num} ico="back" onClick=${function () { setStatus(d, 'open'); }}>reopen<//>`;
    }
    return html`<li key=${d.num} className=${itemCls(d)} data-ikey=${'debt-' + d.num}>
      <div className="it-head"><span className="it-num">${'[' + d.num + ']'}</span>${meta
        ? html`<span className="it-meta" title=${stamp ? 'Last status change' : undefined}>${meta}</span>` : null}<${NewMark} on=${d.new} /></div>
      <div className="it-text"><${Rich} text=${d.text} /></div>
      <div className="acts">${acts}</div>
    </li>`;
  }

  function group(list, boxId, name) {
    const nNew = list.filter(function (d) { return d.new; }).length;
    return html`<details className="sub" id=${boxId + '-box'} hidden=${!list.length}>
      <summary id=${boxId + '-sum'}>${name + ' (' + list.length + ')' + (nNew ? ', ' + nNew + ' new' : '')}</summary>
      <ul id=${boxId}>${list.map(debtItem)}</ul>
    </details>`;
  }

  return html`<section className="sec" aria-labelledby="h-debts">
    <h3 id="h-debts">Debts <span className="cnt" id="debts-cnt">${open.length ? open.length + ' open' : ''}</span></h3>
    <${QuickAdd} formId="debt-add" inputId="debt-text" path="/api/debt/add" done="Debt added"
      placeholder="New debt: what is left to do" label="New debt" />
    <div className="c-list" ...${busy(c)}>
      <ul id="debts-open">${c ? (open.length ? open.map(debtItem) : html`<li className="empty">No open debts.</li>`) : null}</ul>
      <div className="later" hidden=${!def.length && !closed.length}>
        ${group(def, 'debts-def', 'Deferred')}
        ${group(closed, 'debts-closed', 'Done and dropped')}
      </div>
    </div>
  </section>`;
}

/* ---------- inbox ---------- */

function Inbox({ c }) {
  const all = c ? byStampNewestFirst(c.notes) : [];
  const nNew = all.filter(function (n) { return n.status === 'new'; });
  const nRead = all.filter(function (n) { return n.status !== 'new'; });
  // the head of a note: its sender, the one strong word of the line, then its stamp and "new"
  function noteItem(n) {
    return html`<li key=${n.key} className=${itemCls(n)} data-ikey=${'note-' + n.key}>
      <div className="it-head">${n.from ? html`<${TopicButton} id=${n.from} label=${n.from_label} />` : html`<span>an unknown topic</span>`}${n.date
        ? html`<span className="it-meta">${n.date}</span>` : null}<${NewMark} on=${n.new} /></div>
      <div className="it-text"><${Rich} text=${n.text} /></div>
      <div className="acts">
        ${n.status === 'new' ? html`<${Act} title="Mark the note as read" fkey=${'read-' + n.key} ico="read"
          onClick=${function () { call('/api/note/read', { id: c.id, key: n.key }); }}>mark read<//>` : null}
        <${Act} title="Turn the note into an open debt of this topic" fkey=${'todebt-' + n.key} ico="todebt"
          onClick=${function () { call('/api/note/debt', { id: c.id, key: n.key }).then(function (res) { if (res.ok) toast('The note is now a debt'); }); }}>make a debt<//>
      </div>
    </li>`;
  }
  return html`<section className="sec" aria-labelledby="h-notes">
    <h3 id="h-notes">Inbox <span className="cnt" id="notes-cnt">${nNew.length ? nNew.length + ' unread' : ''}</span></h3>
    <div className="c-list" ...${busy(c)}>
      <ul id="notes-new">${c ? (nNew.length ? nNew.map(noteItem) : html`<li className="empty">${c.notes.length ? 'No new notes.' : 'No notes from other topics yet.'}</li>`) : null}</ul>
      <div className="later" hidden=${!nRead.length}>
        <details className="sub" id="notes-read-box">
          <summary id="notes-read-sum">${'Read (' + nRead.length + ')'}</summary>
          <ul id="notes-read">${nRead.map(noteItem)}</ul>
        </details>
      </div>
    </div>
  </section>`;
}

/* ---------- conclusions ---------- */

function Conclusions({ c }) {
  const list = c ? byStampNewestFirst(c.conclusions) : [];
  return html`<section className="sec" aria-labelledby="h-concl">
    <h3 id="h-concl">Conclusions <span className="cnt" id="concl-cnt">${list.length ? String(list.length) : ''}</span></h3>
    <${QuickAdd} formId="concl-add" inputId="concl-text" path="/api/conclusion/add" done="Conclusion recorded"
      placeholder="New conclusion: what was decided or learned" label="New conclusion" />
    <ul id="concl" className="c-list" ...${busy(c)}>${c ? (list.length ? list.map(function (x) {
      return html`<li key=${x.key} className=${itemCls(x)}>
        ${x.date || x.new ? html`<div className="it-head">${x.date ? html`<span className="it-meta">${x.date}</span>` : null}<${NewMark} on=${x.new} /></div>` : null}
        <div className="it-text"><${Rich} text=${x.text} /></div>
      </li>`;
    }) : html`<li className="empty">No conclusions yet.</li>`) : null}</ul>
  </section>`;
}

/* ---------- links ---------- */

// What this topic sees. A row is two lines: the linked topic (its colour, its name, "new" and, at the right end,
// the button that removes the link), then the three-way switch of the mode, each way with its sample line. A form
// above the rows adds a link: the topic is chosen in a field that filters them as it is typed in, the mode in a
// list that says what the session receives in each (Choosers.js).
function Sees({ c }) {
  const [to, setTo] = useState(''), [text, setText] = useState(''), [mode, setMode] = useState('conclusions_only');
  const field = useRef(null);
  const list = c ? c.sees : [];
  // the topics the current one can still link to
  const have = {};
  (c && c.id === store.cur ? c.sees : []).forEach(function (l) { have[l.to] = true; });
  const targets = store.topics.slice().sort(function (a, b) { return a.label.localeCompare(b.label); })
    .filter(function (t) { return t.id !== store.cur && !have[t.id]; });
  const chosen = to && targets.some(function (t) { return t.id === to; }) ? to : '';
  // a choice that is no longer offered is dropped, with its name in the field
  useEffect(function () { if (to && !chosen) { setTo(''); setText(''); } });

  function submit(e) {
    e.preventDefault();
    let id = chosen;
    if (!id) {           // a short name typed in full, not chosen from the list, counts as chosen
      const q = text.trim().toLowerCase();
      const same = q ? targets.filter(function (t) { return t.label.toLowerCase() === q; }) : [];
      if (same.length === 1) id = same[0].id;
    }
    if (!id) { toast('Choose a topic'); field.current.focus(); return; }
    call('/api/link/set', { from: store.cur, to: id, mode: mode }).then(function (res) {
      if (res.ok) { toast('Link added'); setTo(''); setText(''); loadCard(); }
    });
  }

  function setLink(l, m) {
    if (m !== l.mode) {
      call('/api/link/set', { from: c.id, to: l.to, mode: m }).then(function (res) {
        if (res.ok) { toast('Now ' + MODE_LONG[m] + ' in “' + l.label + '”'); loadCard(); }
      });
    }
  }

  function unlink(l) {
    call('/api/link/remove', { from: c.id, to: l.to }).then(function (res) {
      if (res.ok) { toast('Link to “' + l.label + '” removed'); loadCard(); }
    });
  }

  const options = targets.map(function (t) { return { id: t.id, label: t.label, name: t.name, cls: colorClass(t) }; });
  return html`<section className="sec" aria-labelledby="h-sees">
    <h3 id="h-sees">What this topic sees</h3>
    <form className="qadd link-form" id="link-add" autoComplete="off" onSubmit=${submit}>
      <${TopicChooser} id="link-to" label="Topic this one will see" placeholder="Choose a topic…" topics=${options}
        value=${chosen} text=${text} inputRef=${field}
        onText=${function (v) { setText(v); if (to) setTo(''); }}
        onChoose=${function (id) { setTo(id); setText(store.byId[id] ? store.byId[id].label : id); }} />
      <span className="lf-tail">
        <${ModeChooser} id="link-mode" label="What this topic will see" value=${mode} onChange=${setMode} />
        <button type="submit" className="act">${icon('link')}Link</button>
      </span>
    </form>
    <ul id="sees" className="c-list" ...${busy(c)}>${c ? (list.length ? list.map(function (l) {
      return html`<li key=${l.to} className=${itemCls(l, 'lk')}>
        <div className="lk-head">
          <span className=${'swatch ' + colorClass(l)}></span>
          <${TopicButton} id=${l.to} label=${l.label} />
          <${NewMark} on=${l.new} />
          <${Act} cls="x" title=${'Remove the link: this topic stops seeing “' + l.label + '”'} fkey=${'unlink-' + l.to} ico="x"
            onClick=${function () { unlink(l); }} />
        </div>
        <div className="lk-mode">
          <span className="seg" role="group" aria-label=${'What this topic sees in “' + l.label + '”'}>${MODES.map(function (m) {
            return html`<button key=${m} type="button" title=${MODE_LONG[m]} data-fkey=${'mode-' + l.to + '-' + m}
              aria-pressed=${String(m === l.mode)} onClick=${function () { setLink(l, m); }}><${ModeLine} mode=${m} />${MODE_SHORT[m]}</button>`;
          })}</span>
        </div>
      </li>`;
    }) : html`<li className="empty">This topic sees no other topics.</li>`) : null}</ul>
  </section>`;
}

// Who looks at this topic: rows built as those of "What this topic sees", the mode a pill
function SeenBy({ c }) {
  const list = c ? c.seen_by : [];
  return html`<section className="sec" aria-labelledby="h-seenby">
    <h3 id="h-seenby">Who looks at this topic</h3>
    <ul id="seenby" className="c-list" ...${busy(c)}>${c ? (list.length ? list.map(function (l) {
      return html`<li key=${l.from} className=${itemCls(l, 'lk')}>
        <div className="lk-head">
          <span className=${'swatch ' + colorClass(l)}></span>
          <${TopicButton} id=${l.from} label=${l.label} />
          <${NewMark} on=${l.new} />
        </div>
        <div className="lk-mode"><span className="mode-pill"><${ModeLine} mode=${l.mode} />${MODE_LONG[l.mode]}</span></div>
      </li>`;
    }) : html`<li className="empty">No topic looks at this one.</li>`) : null}</ul>
  </section>`;
}

// The topic's colour: its family's (no colour of its own, the default) or one of the palette. Radio buttons, one
// group, drawn as swatches: Tab comes in at the chosen one, the arrows choose (keys.js leaves them to a field), and
// the chosen one is ringed. It is the current topic's as the map has it, so it never waits for the card. The drawn
// topic takes the choice at once, as a dragged dot takes its place (and gets its colour back if the server refuses
// it); the state file's new version then brings it to the map, the card head and other topics' link lists.
// Choices made one after the other before their answers come: only the latest one's answer counts, and a failure
// gives back the colour the server last confirmed, not one of the choices it never took.
const colorWait = Object.create(null);    // topic id -> {req: its latest choice, ok: its confirmed colour}
let colorReq = 0;

function ColorRow() {
  const t = store.byId[store.cur];
  if (!t) return null;
  function choose(v) {
    const req = ++colorReq;
    // with no choice of the topic on its way, the colour drawn is the one the server has
    const w = colorWait[t.id] || (colorWait[t.id] = { ok: t.color });
    w.req = req;
    t.color = v;
    setState({});
    call('/api/topic/color', { id: t.id, color: v }).then(function (res) {
      if (res.ok) w.ok = v;
      if (w.req !== req) return;
      delete colorWait[t.id];
      if (!res.ok) { t.color = w.ok; setState({}); }
    });
  }
  const own = t.color != null ? t.color : null;
  return html`<section className="sec c-color-sec" aria-labelledby="h-color">
    <h3 id="h-color">Colour</h3>
    <div className="colors" role="radiogroup" aria-labelledby="h-color">
      <label className="col-pick is-fam" title="The colour of the topic's family, which new topics next to it get too">
        <input type="radio" name="topic-color" checked=${own === null} onChange=${function () { choose(null); }} />
        <span className=${'swatch ' + colorClass({ family: t.family })}></span>As the family
      </label>
      ${COLOR_NAMES.map(function (name, i) {
        return html`<label key=${i} className="col-pick" title=${name[0].toUpperCase() + name.slice(1)}>
          <input type="radio" name="topic-color" aria-label=${name} checked=${own === i} onChange=${function () { choose(i); }} />
          <span className=${'swatch col-' + i}></span>
        </label>`;
      })}
    </div>
  </section>`;
}

// the topic's description, as its card file has it (written by the topic's session or by hand)
function About({ c }) {
  return html`<section className="sec c-about-sec" aria-labelledby="h-about">
    <h3 id="h-about">About</h3>
    <p className="c-about c-list" id="c-about" ...${busy(c)}>${c ? c.about || 'No description yet.' : ''}</p>
  </section>`;
}

/* ---------- the card ---------- */

// The head: the colour, the family and the title. The description is the title's tooltip once the card on screen
// is the current topic's. When that card has new items, an asterisk in the colour of "new" follows the title; its
// own tooltip (and, for a screen reader, its label) says what "new" means: added or changed since the owner last
// left this topic, which it dates.
function CardHead({ c }) {
  const t = store.byId[store.cur], own = !!c && c.id === store.cur;
  const about = own && c.about ? c.about : undefined;
  const anyNew = own && c.conclusions.concat(c.debts, c.notes, c.sees, c.seen_by).some(function (x) { return x.new; });
  const lv = anyNew ? visitTime(c.last_visit) : null;
  const what = anyNew ? '“new” marks what was added or changed ' + (lv ? 'since you last left this topic, ' + lv
    : 'since this card appeared; you have not visited this topic yet') + '.' : '';
  return html`<div className="c-head">
    <span className=${t ? 'swatch ' + colorClass(t) : 'swatch'} id="c-swatch"></span>
    <span className="fam" id="c-fam">${t ? (store.live.families || {})[t.family] || '' : ''}</span>
    <h2 className="c-name" id="c-name" title=${about}>${t ? t.name : '…'}${anyNew
      ? html`<span className="new-star" id="c-new" role="img" aria-label=${what} title=${what}>*</span>` : null}</h2>
  </div>`;
}

const TAB_NAMES = { debts: 'Debts', conclusions: 'Conclusions', conversation: 'Conversation', settings: 'Settings' };

// A tab chosen with the mouse or the keys; it is kept when the topic changes and remembered by the browser.
// Entering the Conversation tab loads it anew (HistoryPanel.js); leaving it lets go of what it had loaded.
function selectTab(tab, focus) {
  if (tab !== store.tab) {
    try { localStorage.setItem(TAB_KEY, tab); } catch (e) {}
    setState({ tab: tab, hist: null });
  }
  if (focus) document.getElementById('tab-' + tab).focus();
}

// On the tab strip Left and Right go to the tab before or after (round the ends), Home and End to the first
// and the last; the tab is selected at once and keeps the keyboard. The keys are cancelled, so keys.js does
// not also switch topics with them (Up and Down still do).
function onTabKey(e) {
  if (e.ctrlKey || e.altKey || e.metaKey) return;
  const i = TABS.indexOf(store.tab), n = TABS.length;
  const to = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: n - 1 }[e.key];
  if (to === undefined) return;
  e.preventDefault();
  selectTab(TABS[(to + n) % n], true);
}

function TabStrip({ c }) {
  const t = store.byId[store.cur], live = store.live, own = !!c && c.id === store.cur;
  // Debts: the open debts and, apart from them (never added in), the unread notes of the Inbox; from the card
  // when it is the current topic's, else the map's live numbers of the topic
  const open = own ? c.debts.filter(function (d) { return d.state === 'open'; }).length : (t && t.open) || 0;
  const unread = own ? c.notes.filter(function (n) { return n.status === 'new'; }).length : (t && t.unread) || 0;
  const concl = own ? c.conclusions.length : 0;
  // the map's state counts the messages of the server's current topic: shown only when that is this one
  const msgs = live && live.current === store.cur ? live.history_count : undefined;
  const shown = {          // [what the tab shows after its name, what a screen reader says for the tab]
    debts: [html`${open ? html`<span className="tab-n" title="Open debts">${open}</span>` : null}${unread
      ? html`<span className="tab-n is-mail" title="Unread notes in the Inbox"><span className="dia">◆</span>${unread}</span>` : null}`,
      'Debts' + (open ? ', ' + open + ' open' : '') + (unread ? ', ' + unread + (unread === 1 ? ' unread note' : ' unread notes') + ' in the Inbox' : '')],
    conclusions: [concl ? html`<span className="tab-n">${concl}</span>` : null, 'Conclusions' + (concl ? ', ' + concl : '')],
    conversation: [msgs !== undefined ? html`<span className="tab-n">${msgs}</span>` : null,
      'Conversation' + (msgs !== undefined ? ', ' + msgs + (msgs === 1 ? ' message' : ' messages') : '')],
    settings: [null, 'Settings'],
  };
  return html`<div className="c-tabs" role="tablist" aria-label="Parts of the card" onKeyDown=${onTabKey}>
    ${TABS.map(function (tab) {
      const on = tab === store.tab;
      return html`<button key=${tab} type="button" role="tab" id=${'tab-' + tab} aria-selected=${String(on)}
          aria-controls=${'panel-' + tab} aria-label=${shown[tab][1]} tabIndex=${on ? 0 : -1}
          onClick=${function () { selectTab(tab); }}>${TAB_NAMES[tab]}${shown[tab][0]}</button>`;
    })}
  </div>`;
}

// The map gives its height to the card, and comes back with the view it had (view.js keeps it and follows
// a topic chosen meanwhile once the map shows). The map stays drawn, only hidden; not remembered on reload.
function toggleCardFull() {
  setState({ cardFull: !store.cardFull });
  if (!store.cardFull) askView(false);
}

function Panel({ tab, onKeyDown, children }) {
  return html`<div className="c-panel" role="tabpanel" id=${'panel-' + tab} aria-labelledby=${'tab-' + tab}
    hidden=${store.tab !== tab} onKeyDown=${onKeyDown}>${children}</div>`;
}

export function Card() {
  const c = store.card;
  useLayoutEffect(function () {
    const k = keepFocus, a = document.activeElement;
    keepFocus = null;
    if (!k || !c || c.id !== k.topic || store.tab !== k.tab) return;
    if (a && a.dataset && a.dataset.fkey === k.key) return;  // the same control is still there and focused
    const panel = document.getElementById('panel-' + store.tab);
    const f = panel.querySelector('[data-fkey="' + CSS.escape(k.key) + '"]') ||
      (k.row ? panel.querySelector('[data-ikey="' + CSS.escape(k.row) + '"] [data-fkey]') : null);
    if (!f) return;
    const group = f.closest('details');
    (group && !group.open ? group.querySelector('summary') : f).focus();
  });
  // with the terminal in the window the card can take the keyboard while it takes the map's place (TerminalPane.js)
  return html`<section className="card" id="card" aria-label="Card of the current topic" tabIndex=${store.embedded ? -1 : undefined}>
    <${CardHead} c=${c} />
    <div className="card-msg" id="card-msg" hidden=${store.cardMsg === null}>${store.cardMsg}</div>
    <div className="c-body" hidden=${store.oldServer}>
      <div className="c-tabbar">
        <${TabStrip} c=${c} />
        <button type="button" className="vbtn c-full" id="card-full" aria-controls="stage" onClick=${toggleCardFull}
          title=${store.cardFull ? 'Show the map again, with the view it had' : 'Hide the map: the card takes the whole height'}>${icon(store.cardFull ? 'down' : 'up')}${store.cardFull ? 'Show map' : 'Hide map'}</button>
      </div>
      <${Panel} tab="debts">
        <div className="c-cols">
          <${Inbox} c=${c} />
          <${Debts} c=${c} />
        </div>
      <//>
      <${Panel} tab="conclusions"><${Conclusions} c=${c} /><//>
      <${Panel} tab="conversation" onKeyDown=${onConversationKey}><${HistoryPanel} /><//>
      <${Panel} tab="settings">
        <div className="c-cols">
          <${Sees} c=${c} />
          <${SeenBy} c=${c} />
        </div>
        <${ColorRow} />
        <${About} c=${c} />
      <//>
    </div>
  </section>`;
}
