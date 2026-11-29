// The new-topic dialog (the N key, the header button, or Ctrl+Alt+N in the terminal through the server).
import { store } from './store.js';
import { toast } from './dom.js';
import { closeHistory } from './history.js';
import { poll } from './api.js';
import { keyboardInTerminal, focusTerminal, focusMap, awaitTerminal } from './term.js';

const nd = document.getElementById('nd');
let ndBack = null;         // where the focus goes back to when the dialog closes
let ndBackTerm = false;    // ... or the terminal, when the dialog was opened from there
let uiSeen = null;         // number of the last request of the terminal that was handled

export function openNew() {
  if (!store.state || store.oldServer) return;
  if (store.histOpen) closeHistory();
  store.newOpen = true;
  ndBackTerm = keyboardInTerminal();
  ndBack = document.activeElement;
  nd.hidden = false;
  document.getElementById('nd-err').textContent = '';
  const t = store.byId[store.cur];
  document.getElementById('nd-legend').textContent = 'How the new topic sees the current topic “' + (t ? t.label : '') + '”';
  document.getElementById('nd-name').focus();
}

export function closeNew(created) {
  if (!store.newOpen) return;
  store.newOpen = false;
  nd.hidden = true;
  if (ndBackTerm) {
    if (created === true) awaitTerminal();  // the new topic's frame takes the keyboard once it is there
    else focusTerminal();
  } else if (ndBack && ndBack.focus) ndBack.focus();
}

document.getElementById('new-btn').addEventListener('click', openNew);
document.getElementById('nd-cancel').addEventListener('click', closeNew);
nd.addEventListener('mousedown', function (e) { if (e.target === nd) closeNew(); });
document.getElementById('nd-form').addEventListener('submit', function (e) {
  e.preventDefault();
  const name = document.getElementById('nd-name').value.trim();
  const err = document.getElementById('nd-err');
  if (!name) { err.textContent = 'Write a name for the topic.'; document.getElementById('nd-name').focus(); return; }
  const mode = (document.querySelector('input[name="nd-mode"]:checked') || {}).value || 'conclusions_only';
  const okBtn = document.getElementById('nd-ok');
  okBtn.disabled = true;
  err.textContent = '';
  fetch('/api/topic/create', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: name, thought: document.getElementById('nd-thought').value, mode: mode, from: store.cur }) })
    .then(function (r) { return r.json(); })
    .then(function (res) {
      okBtn.disabled = false;
      if (!res.ok && !res.id) { err.textContent = res.message || 'Could not create the topic.'; return; }
      document.getElementById('nd-name').value = '';
      document.getElementById('nd-thought').value = '';
      document.querySelector('input[name="nd-mode"][value="conclusions_only"]').checked = true;
      ndBack = null;
      closeNew(true);
      toast(res.message || 'Topic created');
      poll(true);
    })
    .catch(function () { okBtn.disabled = false; err.textContent = 'The map server is not responding.'; });
});

// a request from the terminal (Ctrl+Alt+N, Ctrl+Alt+Space) comes with the state
export function handleUi(ui) {
  if (!ui) return;
  if (uiSeen === null) { uiSeen = ui.n; return; }      // a request made before this page loaded is not replayed
  if (ui.n !== uiSeen) {
    uiSeen = ui.n;
    if (ui.action === 'new_topic' && ui.age < 15) openNew();
    else if (ui.action === 'focus_map' && ui.age < 15) focusMap();
  }
}
