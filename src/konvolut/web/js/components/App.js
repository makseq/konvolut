// The page: header, message bar, map, the bar that shares the height between the map and the card, the
// card (its tabs hold the conversation too), the new-topic dialog and the toast. App is the only component
// that follows the store; the rest re-render with it.
// With the terminal in the window, the terminal pane and its divider come first and the rest is the
// side on the right. The pane is always the first child, so its element (and the frames in it) is never
// made anew by a render. The map stays drawn while the card takes its place (it is only hidden).
import { html, useEffect } from '../lib.js';
import { store, useStore } from '../store.js';
import { installKeys } from '../keys.js';
import { Header, Notice } from './Header.js';
import { MapCanvas } from './MapCanvas.js';
import { MapSplit } from './MapSplit.js';
import { Card } from './Card.js';
import { NewTopicDialog } from './NewTopicDialog.js';
import { Toast } from './Toast.js';
import { TerminalPane } from './TerminalPane.js';

export function App() {
  useStore();
  useEffect(installKeys, []);
  useEffect(function () {
    const t = store.byId[store.cur];
    if (t) document.title = 'Konvolut: ' + t.label;
  });
  return html`
    <${TerminalPane} />
    <div className="side" id="side">
      <${Header} />
      <${Notice} />
      <div className=${store.cardFull ? 'main is-card-full' : 'main'} id="main">
        <${MapCanvas} />
        <${MapSplit} />
        <${Card} />
      </div>
    </div>
    <${NewTopicDialog} />
    <${Toast} />`;
}
