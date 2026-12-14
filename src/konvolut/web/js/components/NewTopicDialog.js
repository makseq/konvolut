// The new-topic dialog (the N key, the header button, or Ctrl+Alt+N in the terminal through the server).
// It stays drawn while closed, so what was typed before Esc is still there when it opens again.
// Opened from the terminal side, it gives the keyboard back to the terminal when it closes. It does not open while
// the search is open (by any path: a key, the header button, a request of the terminal), so it is never under it.
import { html, useState, useLayoutEffect } from '../lib.js';
import { store, setState } from '../store.js';
import { createTopic, poll } from '../api.js';
import { toast } from './Toast.js';
import { keyboardInTerminal, focusTerminal, awaitTerminal } from './TerminalPane.js';

const form = { current: null }, nameField = { current: null };
let back = null;           // where the focus goes back to when the dialog closes
let backTerm = false;      // ... or the terminal, when the dialog was opened from there

export function openNew() {
  if (!store.live || store.oldServer || store.searchOpen || store.delOpen) return;
  backTerm = keyboardInTerminal();
  back = document.activeElement;
  const t = store.byId[store.cur];
  setState({ newOpen: true, newN: store.newN + 1, newLabel: t ? t.label : '' });
}

// createdId: the topic just created (its frame takes the keyboard once it is there); not given when cancelled
export function closeNew(createdId) {
  if (!store.newOpen) return;
  setState({ newOpen: false });
  if (backTerm) {
    if (typeof createdId === 'string') awaitTerminal(createdId);
    else focusTerminal();
  } else if (back && back.focus) back.focus();
}

export function submitNew() {               // Ctrl+Enter
  if (form.current) form.current.requestSubmit();
}

const MODE_CHOICES = [
  ['full_history', 'sees everything'],
  ['conclusions_only', 'sees only conclusions'],
  ['occasional_reference', 'occasionally looks into the data'],
  ['none', 'not at all'],
];

export function NewTopicDialog() {
  const [name, setName] = useState(''), [thought, setThought] = useState(''), [mode, setMode] = useState('conclusions_only');
  const [err, setErr] = useState(''), [busy, setBusy] = useState(false);
  useLayoutEffect(function () {             // each opening: no old error, the keyboard in the name field
    if (!store.newN) return;
    setErr('');
    nameField.current.focus();
  }, [store.newN]);

  function submit(e) {
    e.preventDefault();
    const n = name.trim();
    if (!n) { setErr('Write a name for the topic.'); nameField.current.focus(); return; }
    setBusy(true);
    setErr('');
    createTopic({ name: n, thought: thought, mode: mode, from: store.cur })
      .then(function (res) {
        setBusy(false);
        if (!res.ok && !res.id) { setErr(res.message || 'Could not create the topic.'); return; }
        setName(''); setThought(''); setMode('conclusions_only');
        back = null;
        closeNew(res.id);
        toast(res.message || 'Topic created');
        poll(true);
      })
      .catch(function () { setBusy(false); setErr('The map server is not responding.'); });
  }

  return html`<div className="modal" id="nd" hidden=${!store.newOpen} onMouseDown=${function (e) { if (e.target === e.currentTarget) closeNew(); }}>
    <form className="dlg" id="nd-form" role="dialog" aria-modal="true" aria-labelledby="nd-title" autoComplete="off" noValidate ref=${form} onSubmit=${submit}>
      <h2 id="nd-title">New topic</h2>
      <label className="fld">Name
        <input type="text" id="nd-name" maxLength="200" required ref=${nameField} value=${name}
          onInput=${function (e) { setName(e.currentTarget.value); }} />
      </label>
      <label className="fld">First thought <span>(several lines, or nothing)</span>
        <textarea id="nd-thought" rows="4" value=${thought} onInput=${function (e) { setThought(e.currentTarget.value); }}></textarea>
      </label>
      <fieldset>
        <legend id="nd-legend">${store.newN ? 'How the new topic sees the current topic “' + store.newLabel + '”' : 'How the new topic sees the current one'}</legend>
        ${MODE_CHOICES.map(function (m) {
          return html`<label key=${m[0]}><input type="radio" name="nd-mode" value=${m[0]} checked=${mode === m[0]} onChange=${function () { setMode(m[0]); }} /> ${m[1]}</label>`;
        })}
      </fieldset>
      <p className="hint-text">The topic appears next to the current one, in the same family and with the family's colour, and becomes current. Its session starts by itself; the first thought becomes its first message.</p>
      <div className="dlg-btns">
        <button type="submit" className="act is-primary" id="nd-ok" disabled=${busy}>Create</button>
        <button type="button" className="act" id="nd-cancel" onClick=${closeNew}>Cancel</button>
        <span className="it-meta">Ctrl+Enter: create, Esc: close</span>
      </div>
      <p className="dlg-err" id="nd-err" role="alert">${err || null}</p>
    </form>
  </div>`;
}
