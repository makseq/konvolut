// The card of the current topic: debts, inbox, conclusions and links.
//
// What the owner is typing or choosing lives in the components (useState), not in the card data, so a
// redraw of the card (a poll, an answer) never touches it: the quick-add fields and the link form keep
// their text across topic changes too (they are never rebuilt); only the "defer until" picker is
// closed when another topic's card is shown.
import { html, useState, useRef, useEffect, useLayoutEffect } from '../lib.js';
import { store } from '../store.js';
import { MODES, MODE_CLS, MODE_SHORT, MODE_LONG } from '../constants.js';
import { shortDate, visitTime, addDays } from '../dates.js';
import { call, focusTopic, loadCard } from '../api.js';
import { famClass } from './MapCanvas.js';
import { toast } from './Toast.js';
import { histBtnRef, toggleHistory } from './HistoryPanel.js';

// A focused control whose row moves to another list (a note becomes read after "make a debt") is a new
// element after the redraw: rememberFocus() notes its key (data-fkey) before a new card is applied, and
// the card gives the focus to the control with the same key once it is drawn.
let keepFocus = null;

export function rememberFocus() {
  const a = document.activeElement;
  keepFocus = (a && a.dataset && a.dataset.fkey) || null;
}

function NewMark({ on }) {
  return on ? html`<span className="new-mark" title="Added or changed since your last visit to this topic">new</span>` : null;
}

function itemCls(it, extra) {
  return 'it' + (it.new ? ' is-new' : '') + (extra ? ' ' + extra : '');
}

function TopicButton({ id, label }) {
  const t = store.byId[id];
  return html`<button type="button" className="topic-link" title=${t ? 'Go to topic: ' + t.name : undefined}
    onClick=${function () { if (store.byId[id]) focusTopic(id); }}>${'“' + (t ? t.label : label || id) + '”'}</button>`;
}

function Act({ cls, title, fkey, onClick, children }) {
  return html`<button type="button" className=${cls || 'act'} title=${title || undefined} data-fkey=${fkey} onClick=${onClick}>${children}</button>`;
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
    <button type="submit" className="act">Add</button>
  </form>`;
}

/* ---------- debts ---------- */

function Debts({ c }) {
  const [defer, setDefer] = useState(null);   // the open "defer until" picker: {id: topic of the card, num, date}
  const dateRef = useRef(null), focusDate = useRef(false);
  const open = c ? c.debts.filter(function (d) { return d.state === 'open'; }) : [];
  const def = c ? c.debts.filter(function (d) { return d.state === 'deferred'; }) : [];
  const closed = c ? c.debts.filter(function (d) { return d.state === 'done' || d.state === 'dropped'; }) : [];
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

  function debtItem(d) {
    let meta, acts;
    if (d.state === 'open') {
      meta = d.status === 'deferred' ? 'was deferred until ' + d.until + ', the date has passed' : (d.date ? 'open since ' + d.date : '');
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
      ] : html`<${Act} title="Defer until a date" fkey=${'defer-' + d.num}
          onClick=${function () { focusDate.current = true; setDefer({ id: c.id, num: d.num, date: addDays(c.today, 7) }); }}>defer until…<//>`;
      acts = [
        html`<${Act} title="Mark the debt as done" fkey=${'done-' + d.num} onClick=${function () { setStatus(d, 'done'); }}>done<//>`,
        html`<${Act} title="No longer needed: mark it as dropped" fkey=${'drop-' + d.num} onClick=${function () { setStatus(d, 'dropped'); }}>drop<//>`,
        picker,
      ];
    } else {
      meta = d.state === 'deferred' ? 'deferred until ' + d.until : (d.state === 'done' ? 'done' : 'dropped') + (d.date ? ' ' + d.date : '');
      acts = html`<${Act} title="Make the debt open again" fkey=${'reopen-' + d.num} onClick=${function () { setStatus(d, 'open'); }}>reopen<//>`;
    }
    return html`<li key=${d.num} className=${itemCls(d)}>
      <div className="it-text"><span className="it-num">${'[' + d.num + ']'}</span>${d.text}<${NewMark} on=${d.new} /></div>
      <div className="acts">${meta ? html`<span className="it-meta">${meta}</span>` : null}${acts}</div>
    </li>`;
  }

  function group(list, boxId, name) {
    const nNew = list.filter(function (d) { return d.new; }).length;
    return html`<details className="sub" id=${boxId + '-box'} hidden=${c ? !list.length : false}>
      <summary id=${boxId + '-sum'}>${c ? name + ' (' + list.length + ')' + (nNew ? ', ' + nNew + ' new' : '') : ''}</summary>
      <ul id=${boxId}>${list.map(debtItem)}</ul>
    </details>`;
  }

  return html`<section className="sec" aria-labelledby="h-debts">
    <h3 id="h-debts">Debts <span className="cnt" id="debts-cnt">${open.length ? open.length + ' open' : ''}</span></h3>
    <ul id="debts-open">${c ? (open.length ? open.map(debtItem) : html`<li className="empty">No open debts.</li>`) : null}</ul>
    <${QuickAdd} formId="debt-add" inputId="debt-text" path="/api/debt/add" done="Debt added"
      placeholder="New debt: what is left to do" label="New debt" />
    ${group(def, 'debts-def', 'Deferred')}
    ${group(closed, 'debts-closed', 'Done and dropped')}
  </section>`;
}

/* ---------- inbox ---------- */

function Inbox({ c }) {
  const nNew = c ? c.notes.filter(function (n) { return n.status === 'new'; }) : [];
  const nRead = c ? c.notes.filter(function (n) { return n.status !== 'new'; }) : [];
  function noteItem(n) {
    return html`<li key=${n.key} className=${itemCls(n)}>
      <div className="it-text"><span className="it-meta">${shortDate(n.date) + ' from'}</span>${n.from ? html`<${TopicButton} id=${n.from} label=${n.from_label} />` : html`<span>an unknown topic</span>`}${': ' + n.text}<${NewMark} on=${n.new} /></div>
      <div className="acts">
        ${n.status === 'new' ? html`<${Act} title="Mark the note as read" fkey=${'read-' + n.key}
          onClick=${function () { call('/api/note/read', { id: c.id, key: n.key }); }}>mark read<//>` : null}
        <${Act} title="Turn the note into an open debt of this topic" fkey=${'todebt-' + n.key}
          onClick=${function () { call('/api/note/debt', { id: c.id, key: n.key }).then(function (res) { if (res.ok) toast('The note is now a debt'); }); }}>make a debt<//>
      </div>
    </li>`;
  }
  return html`<section className="sec" aria-labelledby="h-notes">
    <h3 id="h-notes">Inbox <span className="cnt" id="notes-cnt">${nNew.length ? nNew.length + ' unread' : ''}</span></h3>
    <ul id="notes-new">${c ? (nNew.length ? nNew.map(noteItem) : html`<li className="empty">${c.notes.length ? 'No new notes.' : 'No notes from other topics yet.'}</li>`) : null}</ul>
    <details className="sub" id="notes-read-box" hidden=${c ? !nRead.length : false}>
      <summary id="notes-read-sum">${c ? 'Read (' + nRead.length + ')' : ''}</summary>
      <ul id="notes-read">${nRead.map(noteItem)}</ul>
    </details>
  </section>`;
}

/* ---------- conclusions ---------- */

function Conclusions({ c }) {
  const list = c ? c.conclusions : [];
  return html`<section className="sec" aria-labelledby="h-concl">
    <h3 id="h-concl">Conclusions <span className="cnt" id="concl-cnt">${list.length ? String(list.length) : ''}</span></h3>
    <ul id="concl">${c ? (list.length ? list.map(function (x) {
      return html`<li key=${x.key} className=${itemCls(x)}>
        <div className="it-text">${x.date ? html`<span className="it-meta">${shortDate(x.date)}</span>` : null}${x.text}<${NewMark} on=${x.new} /></div>
      </li>`;
    }) : html`<li className="empty">No conclusions yet.</li>`) : null}</ul>
    <${QuickAdd} formId="concl-add" inputId="concl-text" path="/api/conclusion/add" done="Conclusion recorded"
      placeholder="New conclusion: what was decided or learned" label="New conclusion" />
  </section>`;
}

/* ---------- links ---------- */

// what this topic sees: the mode is a three-way switch, the link can be removed; a form adds a link
function Sees({ c }) {
  const [to, setTo] = useState(''), [mode, setMode] = useState('conclusions_only');
  const sel = useRef(null);
  const list = c ? c.sees : [];
  // the topics the current one can still link to
  const have = {};
  (c && c.id === store.cur ? c.sees : []).forEach(function (l) { have[l.to] = true; });
  const targets = store.topics.slice().sort(function (a, b) { return a.label.localeCompare(b.label); })
    .filter(function (t) { return t.id !== store.cur && !have[t.id]; });
  const chosen = to && targets.some(function (t) { return t.id === to; }) ? to : '';
  useEffect(function () { if (to && !chosen) setTo(''); });   // a choice that is no longer offered is dropped

  function submit(e) {
    e.preventDefault();
    if (!chosen) { toast('Choose a topic'); sel.current.focus(); return; }
    call('/api/link/set', { from: store.cur, to: chosen, mode: mode }).then(function (res) {
      if (res.ok) { toast('Link added'); setTo(''); loadCard(); }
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

  return html`<section className="sec" aria-labelledby="h-sees">
    <h3 id="h-sees">What this topic sees</h3>
    <ul id="sees">${c ? (list.length ? list.map(function (l) {
      return html`<li key=${l.to} className=${itemCls(l, 'lk')}>
        <span className=${'swatch ' + famClass(l.family)}></span>
        <${TopicButton} id=${l.to} label=${l.label} />
        <span className="seg" role="group" aria-label=${'What this topic sees in “' + l.label + '”'}>${MODES.map(function (m) {
          return html`<button key=${m} type="button" title=${MODE_LONG[m]} data-fkey=${'mode-' + l.to + '-' + m}
            aria-pressed=${String(m === l.mode)} onClick=${function () { setLink(l, m); }}>${MODE_SHORT[m]}</button>`;
        })}</span>
        <${Act} cls="x" title=${'Remove the link: this topic stops seeing “' + l.label + '”'} fkey=${'unlink-' + l.to}
          onClick=${function () { unlink(l); }}>×<//>
        <${NewMark} on=${l.new} />
      </li>`;
    }) : html`<li className="empty">This topic sees no other topics.</li>`) : null}</ul>
    <form className="qadd" id="link-add" autoComplete="off" onSubmit=${submit}>
      <select id="link-to" aria-label="Topic this one will see" ref=${sel} value=${chosen}
          onChange=${function (e) { setTo(e.currentTarget.value); }}>
        <option value="">Choose a topic…</option>
        ${targets.map(function (t) { return html`<option key=${t.id} value=${t.id}>${t.label}</option>`; })}
      </select>
      <select id="link-mode" aria-label="What this topic will see" value=${mode} onChange=${function (e) { setMode(e.currentTarget.value); }}>
        <option value="full_history">sees everything</option>
        <option value="conclusions_only">only conclusions</option>
        <option value="occasional_reference">looks in sometimes</option>
      </select>
      <button type="submit" className="act">Link</button>
    </form>
  </section>`;
}

function SeenBy({ c }) {
  const list = c ? c.seen_by : [];
  return html`<section className="sec" aria-labelledby="h-seenby">
    <h3 id="h-seenby">Who looks at this topic</h3>
    <ul id="seenby">${c ? (list.length ? list.map(function (l) {
      return html`<li key=${l.from} className=${itemCls(l, 'lk')}>
        <span className=${'swatch ' + famClass(l.family)}></span>
        <${TopicButton} id=${l.from} label=${l.label} />
        <span className="mode-pill"><svg width="20" height="8" aria-hidden="true"><line className=${MODE_CLS[l.mode][1]} x1="2" y1="4" x2="19" y2="4" /></svg>${MODE_LONG[l.mode]}</span>
        <${NewMark} on=${l.new} />
      </li>`;
    }) : html`<li className="empty">No topic looks at this one.</li>`) : null}</ul>
  </section>`;
}

/* ---------- the card ---------- */

function CardHead() {
  const t = store.byId[store.cur], hc = store.live ? store.live.history_count : undefined;
  return html`<div className="c-head">
    <span className=${t ? 'swatch ' + famClass(t.family) : 'swatch'} id="c-swatch"></span>
    <span className="fam" id="c-fam">${t ? (store.live.families || {})[t.family] || '' : ''}</span>
    <h2 className="c-name" id="c-name">${t ? t.name : '…'}</h2>
    <button type="button" className="hbtn" id="hist-btn" aria-controls="hist" aria-expanded=${String(store.histOpen)}
      title="Read the messages of this topic only" ref=${histBtnRef} onClick=${toggleHistory}>${'Conversation' + (t && hc !== undefined ? ' (' + hc + ')' : '')}</button>
  </div>`;
}

export function Card() {
  const c = store.card;
  const [aboutOpen, setAboutOpen] = useState(false);
  const box = useRef(null);
  useLayoutEffect(function () {
    if (!keepFocus) return;
    const k = keepFocus, a = document.activeElement;
    keepFocus = null;
    if (a && a.dataset && a.dataset.fkey === k) return;     // the same control is still there and focused
    const f = box.current.querySelector('[data-fkey="' + CSS.escape(k) + '"]');
    if (f) f.focus();
  });
  const anyNew = !!c && c.conclusions.concat(c.debts, c.notes, c.sees, c.seen_by).some(function (x) { return x.new; });
  const lv = c ? visitTime(c.last_visit) : null;
  return html`<section className="card" id="card" aria-label="Card of the current topic" ref=${box}>
    <${CardHead} />
    <p className=${aboutOpen ? 'c-about' : 'c-about is-clamped'} id="c-about" title="Click to show it in full" hidden=${c ? !c.about : false}
      onClick=${function () { setAboutOpen(!aboutOpen); }}>${c ? c.about || '' : ''}</p>
    <p className="c-visit" id="c-visit" hidden=${c ? !anyNew : false}>${anyNew ? '“new”: added or changed ' + (lv ? 'since your last visit here, ' + lv
      : 'since this card appeared; you have not visited this topic yet') + '.' : ''}</p>
    <div className="card-msg" id="card-msg" hidden=${store.cardMsg === null}>${store.cardMsg}</div>
    <div className="c-cols" id="c-cols" hidden=${store.oldServer}>
      <div className="c-col">
        <${Debts} c=${c} />
        <${Inbox} c=${c} />
      </div>
      <div className="c-col">
        <${Conclusions} c=${c} />
        <${Sees} c=${c} />
        <${SeenBy} c=${c} />
      </div>
    </div>
  </section>`;
}
