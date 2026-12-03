// The header (Konvolut's logo and the name of the project the map belongs to, the folder its sessions run in, or
// "Konvolut" when the map server does not say it: an older server, or sessions in the home folder; "Hide" with the terminal in the window: it hides Konvolut, the header, the
// map and the card, not the map alone; "New topic"; the colour scheme; with the terminal in the window, the
// gear of the settings panel, whose only settings so far are the terminal's look, so there is none without a
// terminal, nor with a map server older than this page; the session counter) and the message bar under it. The
// header is one line, exactly --bar-h high (style.css), whatever the width.
import { html } from '../lib.js';
import { store, setState, THEME_KEY } from '../store.js';
import { icon } from '../icons.js';
import { openNew } from './NewTopicDialog.js';
import { toggleSide } from './TerminalPane.js';
import { toggleSettings } from '../settings.js';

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

// [scheme, its name, its tooltip, its icon]
const THEMES = [
  ['auto', 'Auto', 'Colours: light or dark as the system is set', 'auto'],
  ['light', 'Light', 'Colours: always light', 'sun'],
  ['dark', 'Dark', 'Colours: always dark', 'moon'],
];

// The scheme is remembered by the browser and set on <html>, where the stylesheet picks it up; Auto leaves
// it to the system (the stylesheet alone follows a change there). The terminal keeps its own colours in all
// three (the settings panel chooses them).
function setTheme(theme) {
  try {
    if (theme === 'auto') localStorage.removeItem(THEME_KEY); else localStorage.setItem(THEME_KEY, theme);
  } catch (e) {}
  if (theme === 'auto') document.documentElement.removeAttribute('data-theme');
  else document.documentElement.setAttribute('data-theme', theme);
  setState({ theme: theme });
}

function ThemeSwitch() {
  return html`<div className="theme" role="group" aria-label="Colour scheme">${THEMES.map(function (m) {
    return html`<button key=${m[0]} type="button" id=${'theme-' + m[0]} aria-label=${m[1]} title=${m[2]}
      aria-pressed=${String(store.theme === m[0])} onClick=${function () { setTheme(m[0]); }}>${icon(m[3], 16)}</button>`;
  })}</div>`;
}

// Konvolut's logo: a K drawn as a stem and an angle bracket, in the accent colour
function Logo() {
  return html`<svg className="logo" viewBox="0 0 20 20" width="20" height="20" role="img" aria-label="Konvolut">
    <title>Konvolut</title><path d="M3 2h4.4v16H3zM8.6 10 13.4 2h4.8l-4.9 8 4.9 8h-4.8z" /></svg>`;
}

export function Header() {
  const project = store.live && store.live.project;
  return html`<header className="bar">
    <${Logo} />
    <h1 className="app" title=${project ? 'Project folder: ' + project : undefined}>${project || 'Konvolut'}</h1>
    ${store.embedded ? html`<button type="button" className="hbtn" id="side-hide" title="Hide Konvolut, the map and the card: the terminal takes the whole window (key M; Ctrl+Alt+Space in the terminal, or the bar at the right edge, shows Konvolut again)" onClick=${toggleSide}>Hide<kbd>M</kbd></button>` : null}
    <button type="button" className="hbtn is-primary" id="new-btn" title="Create a new topic next to the current one (key N; in the terminal Ctrl+Alt+N)" onClick=${openNew}>${icon('plus', 16)}New topic<kbd>N</kbd></button>
    <${ThemeSwitch} />
    ${store.embedded && store.settings ? html`<button type="button" className="hbtn is-icon" id="settings-btn"
      aria-label="Settings" aria-pressed=${String(store.settingsOpen)} aria-controls="settings"
      title="Konvolut settings" onClick=${toggleSettings}>${icon('gear', 16)}</button>` : null}
    <${Status} />
  </header>`;
}

export function Notice() {
  const msgs = [store.live ? store.live.notice : null];
  if (store.oldServer) msgs.unshift('The map page is newer than the map server. Restart the map: konvolut stop, then konvolut start.');
  const shown = msgs.filter(Boolean);
  return html`<div className="notice" id="notice" role="status" aria-live="polite" hidden=${!shown.length}>${shown.map(function (m) { return html`<p>${m}</p>`; })}</div>`;
}
