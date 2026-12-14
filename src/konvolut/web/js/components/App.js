// The page: header, message bar, map, the bar that shares the height between the map and the card, the
// card (its tabs hold the conversation too), the new-topic dialog, the dialog that deletes a topic, the search dialog
// and the toast. App is the
// only component that follows the store; the rest re-render with it.
// With the terminal in the window, the terminal pane and its divider come first and the rest is the
// side on the right. The pane is always the first child, so its element (and the frames in it) is never
// made anew by a render. The map stays drawn while the card takes its place (it is only hidden). The settings
// panel shares the place of the map and the card: the gear slides them out and the panel in (settings.js); they
// stay drawn at their size, out of reach, so the map is not laid out anew.
import { html, useEffect } from '../lib.js';
import { store, useStore } from '../store.js';
import { installKeys } from '../keys.js';
import { Header, Notice } from './Header.js';
import { MapCanvas } from './MapCanvas.js';
import { MapSplit } from './MapSplit.js';
import { Card } from './Card.js';
import { NewTopicDialog } from './NewTopicDialog.js';
import { DeleteDialog } from './DeleteDialog.js';
import { SearchDialog } from './SearchDialog.js';
import { Toast } from './Toast.js';
import { TerminalPane } from './TerminalPane.js';
import { SettingsPanel } from './SettingsPanel.js';

export function App() {
  useStore();
  useEffect(installKeys, []);
  useEffect(function () {
    const t = store.byId[store.cur];
    if (t) document.title = 'Konvolut: ' + t.label;
  });
  return html`
    <${TerminalPane} />
    <div className=${store.settingsOpen ? 'side is-settings' : 'side'} id="side">
      <${Header} />
      <${Notice} />
      <div className=${store.cardFull ? 'main is-card-full' : 'main'} id="main" inert=${store.settingsOpen}
          aria-hidden=${store.settingsOpen ? 'true' : null}>
        <${MapCanvas} />
        <${MapSplit} />
        <${Card} />
      </div>
      <${SettingsPanel} />
    </div>
    <${NewTopicDialog} />
    <${DeleteDialog} />
    <${SearchDialog} />
    <${Toast} />`;
}
