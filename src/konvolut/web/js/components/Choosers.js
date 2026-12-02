// The two choosers of the link form in the Settings tab (Card.js). The topic to link to is a text field that
// filters a list of topics as it is typed in (an ARIA combobox with a listbox); the mode is a button that opens
// the list of the three modes, each with what this topic's session receives in it (a select-only combobox).
//
// Their lists are drawn in the browser's top layer (the Popover API, popover="manual", shown and hidden here):
// the card scrolls and has containment, which would clip them. A list is placed from its trigger's rectangle,
// below it, or above it when there is more room there; it is at least as wide as the trigger (and as its own
// least width), no higher than the room on screen, and scrolls by itself. It closes when the card (or anything
// else on the page) scrolls, the window changes size, the card's tab or the current topic changes, on a press
// outside the trigger and the list, and when the trigger loses the keyboard.
//
// The keyboard stays on the trigger the whole time: the options never take it (a press on the list is
// cancelled) and aria-activedescendant names the active option. While a list is open every key pressed on its
// trigger is the chooser's: the keys it uses are cancelled and none reaches the page's handler (keys.js), so the
// arrows never switch topics and letters never fire shortcuts; Enter chooses the active option and does not
// submit the form (with the list closed, Enter in the topic field submits it).
import { html, useState, useRef, useEffect, useLayoutEffect } from '../lib.js';
import { store } from '../store.js';
import { MODES, MODE_CLS, MODE_SHORT, MODE_LONG } from '../constants.js';
import { icon } from '../icons.js';

const GAP = 4, MARGIN = 8;   // between a trigger and its list; the least room between a list and the window's edge
// The least width of the lists: the topic field can be narrow (two columns in the card), and a long short name
// would leave its full name, grey beside it, no room; a mode's line of what the session receives wants more.
const TOPICS_W = 320, MODES_W = 380;

// the sample line of a link mode (solid, dashed, dotted), in the colour of the text round it
export function ModeLine({ mode }) {
  return html`<svg className="mline" width="20" height="8" aria-hidden="true" focusable="false"><line className=${MODE_CLS[mode][1]} x1="2" y1="4" x2="19" y2="4" /></svg>`;
}

// What the session of the topic that looks receives from the topic it looks at, in each mode (context.py: the
// text at the session's start and the changes sent with each message of the owner)
const MODE_GETS = {
  full_history: 'Gets its conclusions and open debts and can read its conversation; new ones come with your messages.',
  conclusions_only: 'Gets its conclusions; new ones come with your messages.',
  occasional_reference: 'Gets one line: what it is about and where its card is; nothing more comes later.',
};

function cancel(e) { e.preventDefault(); }

// A list is placed after every draw while it is open (the topic list changes with each letter typed, and the
// page draws again with every poll). Measuring its full height lifts its height limit for a moment, which
// scrolls a long list back to its top, so the place it was scrolled to is put back. The card's reason popovers
// are placed by it too (Card.js).
export function place(trigger, pop, minWidth) {
  const r = trigger.getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = window.innerHeight;
  const w = Math.min(Math.max(r.width, minWidth || 0), vw - 2 * MARGIN);
  const scrolled = pop.scrollTop;
  pop.style.width = w + 'px';
  pop.style.maxHeight = 'none';
  const h = pop.offsetHeight;
  const below = vh - r.bottom - GAP - MARGIN, above = r.top - GAP - MARGIN;
  const down = h <= below || below >= above;
  const room = Math.max(0, down ? below : above);
  pop.style.maxHeight = room + 'px';
  pop.scrollTop = scrolled;
  pop.style.left = Math.max(MARGIN, Math.min(r.left, vw - MARGIN - w)) + 'px';
  pop.style.top = (down ? r.bottom + GAP : r.top - GAP - Math.min(h, room)) + 'px';
}

// the active option scrolled into the list's view (the list's own scroll only: nothing else on the page moves)
function showActive(pop) {
  const a = pop.querySelector('.is-active');
  if (!a) return;
  const top = a.offsetTop, bottom = top + a.offsetHeight;
  if (top < pop.scrollTop) pop.scrollTop = top;
  else if (bottom > pop.scrollTop + pop.clientHeight) pop.scrollTop = bottom - pop.clientHeight;
}

// The open state of a chooser's list of n options and its active one (-1: none), and the rules that close it
function usePopup(trigger, pop, n, minWidth) {
  const [st, setSt] = useState({ open: false, active: -1 });
  const reveal = useRef(false);   // the active option is to be scrolled into view after the next draw
  const open = st.open, active = Math.min(st.active, n - 1);
  function close() { setSt(function (s) { return s.open ? { open: false, active: -1 } : s; }); }

  useEffect(close, [store.cur, store.tab]);

  useLayoutEffect(function () {
    const p = pop.current;
    if (!p || !p.showPopover) return;
    const shown = p.matches(':popover-open');
    if (!open) { if (shown) p.hidePopover(); return; }
    if (!shown) p.showPopover();
    place(trigger.current, p, minWidth);
    if (reveal.current) { reveal.current = false; showActive(p); }
  });

  // registered as the list opens (a layout effect: no frame passes without them)
  useLayoutEffect(function () {
    if (!open) return undefined;
    function outside(t) { return !trigger.current.contains(t) && !pop.current.contains(t); }
    function press(e) { if (outside(e.target)) close(); }
    function scroll(e) { if (!pop.current.contains(e.target)) close(); }   // the list's own scroll keeps it
    document.addEventListener('pointerdown', press, true);
    document.addEventListener('scroll', scroll, true);
    window.addEventListener('resize', close);
    return function () {
      document.removeEventListener('pointerdown', press, true);
      document.removeEventListener('scroll', scroll, true);
      window.removeEventListener('resize', close);
    };
  }, [open]);

  return {
    open: open,
    active: active,
    close: close,
    openAt: function (i) { reveal.current = true; setSt({ open: true, active: i }); },   // kept within the list as drawn
    // Down from no active option goes to the first, Up to the last; the ends stop
    move: function (d) {
      reveal.current = true;
      setSt({ open: true, active: active < 0 ? (d > 0 ? 0 : n - 1) : Math.max(0, Math.min(n - 1, active + d)) });
    },
    hover: function (i) { if (i !== active) setSt({ open: true, active: i }); },
  };
}

// The list of a chooser: in the top layer, a press on it is cancelled (the trigger keeps the keyboard), a click
// chooses, the pointer makes an option active. items: [{key, id, body}]
function List({ id, label, pop, p, items, chosen, empty, cls, onChoose }) {
  return html`<div className=${'pop ' + cls} popover="manual" ref=${pop} onPointerDown=${cancel} onMouseDown=${cancel}>
    <ul role="listbox" id=${id} aria-label=${label}>${items.map(function (o, i) {
      return html`<li key=${o.key} id=${o.id} role="option" aria-selected=${String(i === p.active)}
          className=${'opt' + (i === p.active ? ' is-active' : '') + (o.key === chosen ? ' is-chosen' : '')}
          onClick=${function () { onChoose(i); }} onPointerMove=${function () { p.hover(i); }}>${o.body}</li>`;
    })}</ul>
    ${items.length ? null : html`<p className="pop-empty">${empty}</p>`}
  </div>`;
}

// The topic to link to. topics: [{id, label, name, cls}], sorted; value: the chosen topic's id or ''; text: what
// the field shows. Typing filters the list by short and full name, ignoring case, and makes its first match
// active; choosing puts the topic's short name in the field. While the field shows the chosen topic, the list
// holds all of them.
export function TopicChooser({ id, label, placeholder, topics, value, text, onText, onChoose, inputRef }) {
  const pop = useRef(null);
  const chosen = value ? topics.filter(function (t) { return t.id === value; })[0] : null;
  const q = text.trim().toLowerCase();
  const list = !q || (chosen && chosen.label === text) ? topics : topics.filter(function (t) {
    return t.label.toLowerCase().indexOf(q) >= 0 || t.name.toLowerCase().indexOf(q) >= 0;
  });
  const p = usePopup(inputRef, pop, list.length, TOPICS_W);
  const at = chosen ? list.indexOf(chosen) : -1;

  function choose(i) { onChoose(list[i].id); p.close(); }
  function onKeyDown(e) {
    if (p.open) {
      e.stopPropagation();
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); p.move(e.key === 'ArrowDown' ? 1 : -1); }
      else if (e.key === 'Enter') { e.preventDefault(); if (p.active >= 0) choose(p.active); else p.close(); }
      else if (e.key === 'Escape') { e.preventDefault(); p.close(); }
      return;
    }
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      p.openAt(at >= 0 ? at : (e.key === 'ArrowDown' ? 0 : list.length - 1));
    }
  }
  const items = list.map(function (t) {
    return { key: t.id, id: id + '-opt-' + t.id, body: html`<span className=${'swatch ' + t.cls}></span><span className="opt-name">${t.label}</span>${t.name !== t.label
      ? html`<span className="opt-sub">${t.name}</span>` : null}` };
  });
  return html`<span className="cb">
    <input type="text" id=${id} ref=${inputRef} value=${text} placeholder=${placeholder} aria-label=${label}
      role="combobox" aria-autocomplete="list" aria-expanded=${String(p.open)} aria-controls=${id + '-list'}
      aria-activedescendant=${p.open && p.active >= 0 ? items[p.active].id : undefined}
      onInput=${function (e) { onText(e.currentTarget.value); p.openAt(0); }}
      onClick=${function () { if (!p.open) p.openAt(at); }} onKeyDown=${onKeyDown} onBlur=${p.close} />
    ${icon('chev', 12)}
    <${List} id=${id + '-list'} label="Topics" pop=${pop} p=${p} items=${items} chosen=${value} cls="pop-topics"
      empty=${'No topic matches “' + text.trim() + '”'} onChoose=${choose} />
  </span>`;
}

// The mode of a new link: the button shows the chosen mode's sample line and short word (it keeps the width of the
// longest, so it does not jump); its list shows each mode's sample line, name and what the session receives.
// Enter, Space and Down open the list; with the list open, Up and Down move, Enter (or Space) chooses, Esc closes.
export function ModeChooser({ id, label, value, onChange }) {
  const btn = useRef(null), pop = useRef(null);
  const p = usePopup(btn, pop, MODES.length, MODES_W);
  const at = MODES.indexOf(value);

  function choose(i) { onChange(MODES[i]); p.close(); }
  function onKeyDown(e) {
    if (p.open) {
      e.stopPropagation();
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); p.move(e.key === 'ArrowDown' ? 1 : -1); }
      else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(p.active >= 0 ? p.active : at); }
      else if (e.key === 'Escape') { e.preventDefault(); p.close(); }
      return;
    }
    if (e.ctrlKey || e.altKey || e.metaKey) return;
    if (e.key === 'Enter' || e.key === ' ' || e.key === 'ArrowDown') { e.preventDefault(); p.openAt(at); }
  }
  // a button is pressed by Space when the key is released: the key down has already opened or chosen
  function onKeyUp(e) { if (e.key === ' ') e.preventDefault(); }
  const items = MODES.map(function (m) {
    return { key: m, id: id + '-opt-' + m, body: html`<${ModeLine} mode=${m} /><span className="opt-name">${MODE_LONG[m]}</span>${m === value
      ? icon('check', 12) : null}<span className="opt-desc">${MODE_GETS[m]}</span>` };
  });
  return html`<button type="button" className="mode-btn" id=${id} ref=${btn} aria-label=${label}
      role="combobox" aria-haspopup="listbox" aria-expanded=${String(p.open)} aria-controls=${id + '-list'}
      aria-activedescendant=${p.open && p.active >= 0 ? items[p.active].id : undefined}
      onClick=${function () { if (p.open) p.close(); else p.openAt(at); }} onKeyDown=${onKeyDown} onKeyUp=${onKeyUp} onBlur=${p.close}>
    <${ModeLine} mode=${value} />
    <span className="mode-words">${MODES.map(function (m) {
      return html`<span key=${m} className=${m === value ? 'is-on' : undefined} aria-hidden=${m === value ? undefined : 'true'}>${MODE_SHORT[m]}</span>`;
    })}</span>
    ${icon('chev', 12)}
  </button>
  <${List} id=${id + '-list'} label="Modes" pop=${pop} p=${p} items=${items} chosen=${value} cls="pop-modes" onChoose=${choose} />`;
}
