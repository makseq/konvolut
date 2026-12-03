// Entry point of the page: draws the components into #app and starts polling the server.
//
//   lib.js        the libraries (Preact, htm): the only importer of web/vendor/
//   store.js      the state the components are drawn from        api.js     the server calls and their order
//   view.js       zoom, pan and the automatic view (maths)        keys.js    keyboard
//   constants.js  drawing sizes (in sync with layout.py)          dates.js   how dates are shown
//   icons.js      the line icons of the buttons                  theme.js   the colour scheme before the
//                                                                           first paint (a classic script)
//   settings.js   the settings panel's state, saves and the terminals' look; look.js its pure parts (node tests)
//   search.js     the words of a search and their marks in a text (node tests)
//   components/   App, Header (with the message bar), MapCanvas (+ Legend), MapSplit (the bar between the
//                 map and the card), Card (with its tabs; the Conversation tab is HistoryPanel),
//                 NewTopicDialog, SearchDialog (Ctrl+F), Toast, TerminalPane (the terminal in the map window),
//                 SettingsPanel
import { html, render } from './lib.js';
import { App } from './components/App.js';
import { poll } from './api.js';

render(html`<${App} />`, document.getElementById('app'));
poll();
setInterval(poll, 500);
