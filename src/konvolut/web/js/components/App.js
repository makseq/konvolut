// The page: header, message bar, map and card (with the conversation panel over them), the new-topic
// dialog and the toast. App is the only component that follows the store; the rest re-render with it.
import { html, useEffect } from '../lib.js';
import { store, useStore } from '../store.js';
import { installKeys } from '../keys.js';
import { Header, Notice } from './Header.js';
import { MapCanvas } from './MapCanvas.js';
import { Card } from './Card.js';
import { HistoryPanel } from './HistoryPanel.js';
import { NewTopicDialog } from './NewTopicDialog.js';
import { Toast } from './Toast.js';

export function App() {
  useStore();
  useEffect(installKeys, []);
  useEffect(function () {
    const t = store.byId[store.cur];
    if (t) document.title = 'Konvolut: ' + t.label;
  });
  return html`
    <${Header} />
    <${Notice} />
    <div className="main" id="main">
      <${MapCanvas} />
      <${Card} />
      <${HistoryPanel} />
    </div>
    <${NewTopicDialog} />
    <${Toast} />`;
}
