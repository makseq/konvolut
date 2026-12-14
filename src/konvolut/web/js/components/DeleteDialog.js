// The dialog that deletes a topic, opened from the danger zone of the card's Settings tab. It names the topic, says
// what goes and what is kept, and asks whether the topic's Claude Code session goes too (not ticked at first: that
// conversation cannot be brought back). The keyboard starts on Cancel; Esc (keys.js) and a press outside close it.
// While the server deletes, nothing closes it and its buttons wait; a refusal shows under them.
import { html, useState, useLayoutEffect } from '../lib.js';
import { store, setState } from '../store.js';
import { deleteTopic } from '../api.js';

const cancelBtn = { current: null };
let back = null;           // where the focus goes back to when the dialog closes
let deleting = false;      // the server is deleting: the dialog stays until its answer

export function openDelete() {
  const t = store.byId[store.cur];
  if (!t || !store.live || store.oldServer || store.newOpen || store.searchOpen) return;
  back = document.activeElement;
  setState({ delOpen: true, delId: t.id, delN: store.delN + 1 });
}

export function closeDelete() {
  if (!store.delOpen || deleting) return;
  setState({ delOpen: false });
  if (back && back.focus && back.isConnected) back.focus();
  back = null;
}

export function DeleteDialog() {
  const [session, setSession] = useState(false), [busy, setBusy] = useState(false), [err, setErr] = useState('');
  useLayoutEffect(function () {            // each opening: nothing ticked, no old error, the keyboard on Cancel
    if (!store.delN) return;
    setSession(false);
    setErr('');
    cancelBtn.current.focus();
  }, [store.delN]);
  const t = store.byId[store.delId];
  const name = t ? t.label : store.delId || '';

  function submit(e) {
    e.preventDefault();
    if (busy || !t) return;
    setBusy(true);
    setErr('');
    deleting = true;
    deleteTopic(t.id, session).then(function (res) {
      deleting = false;
      setBusy(false);
      if (!res.ok) { setErr(res.message || 'Could not delete the topic.'); return; }
      closeDelete();
    });
  }

  return html`<div className="modal" id="dd" hidden=${!store.delOpen}
      onMouseDown=${function (e) { if (e.target === e.currentTarget) closeDelete(); }}>
    <form className="dlg" id="dd-form" role="alertdialog" aria-modal="true" aria-labelledby="dd-title"
        aria-describedby="dd-what" noValidate onSubmit=${submit}>
      <h2 id="dd-title">Delete “${name}”?</h2>
      <p className="hint-text" id="dd-what">The topic leaves the map with its links, and its session in the terminal
        ends. Its card (conclusions, debts, notes) and its imported conversation are kept in the map's folder <code>deleted</code>.</p>
      <label className="dd-check">
        <input type="checkbox" id="dd-session" checked=${session}
          onChange=${function (e) { setSession(e.currentTarget.checked); }} />
        <span>Delete its Claude Code session too?
          <span className="dd-sub">The conversation file goes for good: <code>claude --resume</code> will no longer find it.</span></span>
      </label>
      <div className="dlg-btns">
        <button type="submit" className="act is-danger" id="dd-ok" aria-disabled=${busy ? 'true' : null}>
          ${busy ? 'Deleting…' : session ? 'Delete topic and session' : 'Delete topic'}</button>
        <button type="button" className="act" id="dd-cancel" ref=${cancelBtn}
          onClick=${closeDelete}>Cancel</button>
        <span className="it-meta">Esc: close</span>
      </div>
      <p className="dlg-err" id="dd-err" role="alert">${err || null}</p>
    </form>
  </div>`;
}
