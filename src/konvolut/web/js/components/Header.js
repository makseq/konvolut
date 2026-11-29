// The header (session counter, "New topic") and the message bar under it.
import { html } from '../lib.js';
import { store } from '../store.js';
import { openNew } from './NewTopicDialog.js';

function Status() {
  const st = store.live;
  let text = 'connecting…', title, bad = false;
  if (st) {
    text = st.terminal ? 'sessions: ' + st.sessions : 'terminal not running';
    title = st.terminal ? 'Topic sessions that are open in the terminal' : '';
    bad = !st.terminal;
  }
  if (store.serverDown) { text = 'map server not responding'; bad = true; }
  return html`<span className=${bad ? 'status is-bad' : 'status'} id="status" title=${title}>${text}</span>`;
}

export function Header() {
  return html`<header className="bar">
    <h1 className="app">Konvolut</h1>
    <button type="button" className="hbtn" id="new-btn" title="Create a new topic next to the current one (key N; in the terminal Ctrl+Alt+N)" onClick=${openNew}>New topic<kbd>N</kbd></button>
    <${Status} />
  </header>`;
}

export function Notice() {
  const msgs = [store.live ? store.live.notice : null];
  if (store.oldServer) msgs.unshift('The map page is newer than the map server. Restart the map: konvolut stop, then konvolut start.');
  const shown = msgs.filter(Boolean);
  return html`<div className="notice" id="notice" role="status" aria-live="polite" hidden=${!shown.length}>${shown.map(function (m) { return html`<p>${m}</p>`; })}</div>`;
}
