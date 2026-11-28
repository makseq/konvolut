// The header's session counter and the message bar under it.
import { store } from './store.js';
import { h } from './dom.js';

const status = document.getElementById('status');

export function renderStatus(st) {
  status.textContent = st.terminal ? 'sessions: ' + st.sessions : 'terminal not running';
  status.title = st.terminal ? 'Topic sessions that are open in the terminal' : '';
  status.classList.toggle('is-bad', !st.terminal);
}

export function showServerDown() {
  status.textContent = 'map server not responding';
  status.classList.add('is-bad');
}

export function renderNotice() {
  const box = document.getElementById('notice');
  box.textContent = '';
  const msgs = [store.live.notice];
  if (store.oldServer) msgs.unshift('The map page is newer than the map server. Restart the map: konvolut stop, then konvolut start.');
  msgs.forEach(function (msg) { if (msg) h('p', null, box, msg); });
  box.hidden = !box.childNodes.length;
}
