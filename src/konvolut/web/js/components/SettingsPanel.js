// The settings panel: the gear in the header slides the map and the card out to the left and this panel in, in
// their place; the gear again or Esc slides them back (settings.js, openSettings and closeSettings, keys.js for
// Esc). It stays drawn while hidden, out of reach (inert), and so do the map and the card while it shows.
//
// Its only section so far is the terminal's look: a colour theme (a card per preset of web/terminal-themes.json:
// its background, text and the 8 normal colours), a background over the theme's (its own, a few presets or any
// colour of the browser's colour field), a font family (the families of look.js's list the browser
// has, each written in its own face), the size and the line height, and "Reset to defaults". The terminal on the
// left is the preview: every change goes to it at once, and is kept for every map on the computer.
import { html } from '../lib.js';
import { store } from '../store.js';
import { icon } from '../icons.js';
import { FONTS, SIZES, LINES, BACKGROUNDS, fontCss, themeIn, familyIn, sizeIn, lineIn, step } from '../look.js';
import { editTerminal } from '../settings.js';

const ANSI = ['black', 'red', 'green', 'yellow', 'blue', 'magenta', 'cyan', 'white'];

// The families of the list the browser has. A family it does not have falls back to the next one of the list,
// so the width of a sample in "<family>", monospace is that of monospace alone, and in "<family>", serif that of
// serif alone; a family it has changes at least one of them (the first when it is the system's monospace font
// itself). The system's monospace is always there.
let available = null;
function fontsHere() {
  if (available) return available;
  const ctx = document.createElement('canvas').getContext('2d');
  const sample = 'mmmmmmmmmmlli1WQ@#0Oo{}';
  function width(font) { ctx.font = '72px ' + font; return ctx.measureText(sample).width; }
  const mono = width('monospace'), serif = width('serif');
  available = FONTS.filter(function (name) {
    if (name === 'monospace') return true;
    const q = '"' + name + '"';
    return width(q + ', monospace') !== mono || width(q + ', serif') !== serif;
  });
  return available;
}

function ThemeCard({ t, on }) {
  const c = t.colors;
  return html`<label className="set-theme" title=${t.name + (t.dark ? ', dark' : ', light')}>
    <input type="radio" name="set-theme" value=${t.id} checked=${on}
      onChange=${function () { editTerminal({ theme: t.id }); }} />
    <span className="set-theme-pre" style=${{ background: c.background, color: c.foreground }} aria-hidden="true">
      <span className="set-theme-text"><span style=${{ color: c.green }}>~</span> ls -a<span className="set-theme-cur" style=${{ background: c.cursor || c.foreground }}></span></span>
      <span className="set-theme-ansi">${ANSI.map(function (k) {
        return html`<span key=${k} style=${{ background: c[k] }}></span>`;
      })}</span>
    </span>
    <span className="set-theme-name">${t.name}${on ? html`<span className="set-theme-on">${icon('check', 13)}</span>` : null}</span>
  </label>`;
}

// The background: the theme's own (no key kept), one of the presets, or any colour (the browser's colour field,
// marked when the kept colour is none of the presets). Each change shows in the terminal at once.
function Background({ chosen, theme }) {
  const other = !!chosen && BACKGROUNDS.indexOf(chosen) < 0;
  const own = theme ? theme.colors.background : '#2b2b2b';
  function swatch(value, label, colour, text) {
    return html`<label key=${label} className="set-bg" title=${label}>
      <input type="radio" name="set-bg" value=${value || ''} checked=${(chosen || null) === value} aria-label=${label}
        onChange=${function () { editTerminal({ background: value }); }} />
      <span className=${'set-bg-sw' + (text ? ' is-text' : '')} style=${{ background: colour, color: text }} aria-hidden="true">${text ? 'Theme' : null}</span>
    </label>`;
  }
  return html`<div className="set-group" role="radiogroup" aria-labelledby="set-bg-h">
    <h4 id="set-bg-h">Background</h4>
    <div className="set-bgs">
      ${swatch(null, "The theme's own", own, theme ? theme.colors.foreground : '#d2d2d2')}
      ${BACKGROUNDS.map(function (c) { return swatch(c, c, c); })}
      <label className=${'set-bg set-bg-other' + (other ? ' is-on' : '')} title="Any colour">
        <input type="color" value=${chosen || own} aria-label="Any colour"
          onInput=${function (e) { editTerminal({ background: e.currentTarget.value.toLowerCase() }); }} />
        <span className="set-bg-sw" style=${{ background: other ? chosen : null }} aria-hidden="true">${other ? null : icon('plus', 14)}</span>
      </label>
    </div>
  </div>`;
}

// A button that can do nothing now (a stepper at its bound, Reset with nothing kept) is marked unavailable with
// aria-disabled, not disabled: a disabled button loses the keyboard, which falls to the page's body, and the next
// Tab starts again from the top of the page. Its press does nothing.
function Stepper({ label, value, text, bounds, by }) {
  function go(dir) {
    if (dir < 0 ? value <= bounds[0] : value >= bounds[1]) return;
    const v = step(value, dir, bounds, by);
    editTerminal(label === 'size' ? { fontSize: v } : { lineHeight: v });
  }
  return html`<div className="set-field">
    <span className="set-label" id=${'set-' + label + '-l'}>${label === 'size' ? 'Size' : 'Line height'}</span>
    <div className="stepper" role="group" aria-labelledby=${'set-' + label + '-l'}>
      <button type="button" aria-label=${label === 'size' ? 'Smaller' : 'Less space between lines'}
        aria-disabled=${value <= bounds[0] ? 'true' : null} onClick=${function () { go(-1); }}>${icon('minus', 14)}</button>
      <output aria-live="polite">${text}</output>
      <button type="button" aria-label=${label === 'size' ? 'Larger' : 'More space between lines'}
        aria-disabled=${value >= bounds[1] ? 'true' : null} onClick=${function () { go(1); }}>${icon('plus', 14)}</button>
    </div>
  </div>`;
}

function Terminal() {
  const s = store.settings, themes = store.themes;
  if (!themes) return html`<p className="set-note">Loading the colour themes…</p>`;
  const theme = themeIn(s, themes), fonts = fontsHere(), family = familyIn(s, fonts);
  const size = sizeIn(s), line = lineIn(s), kept = Object.keys(s.terminal).length > 0;
  return html`
    <div className="set-group" role="radiogroup" aria-labelledby="set-theme-h">
      <h4 id="set-theme-h">Colour theme</h4>
      <div className="set-themes">${themes.themes.map(function (t) {
        return html`<${ThemeCard} key=${t.id} t=${t} on=${!!theme && theme.id === t.id} />`;
      })}</div>
    </div>
    <${Background} chosen=${s.terminal.background || null} theme=${theme} />
    <div className="set-group" role="radiogroup" aria-labelledby="set-font-h">
      <h4 id="set-font-h">Font</h4>
      <div className="set-fonts">${fonts.map(function (name) {
        return html`<label key=${name} className="set-font">
          <input type="radio" name="set-font" value=${name} checked=${name === family}
            onChange=${function () { editTerminal({ fontFamily: name }); }} />
          <span className="set-font-name" style=${{ fontFamily: fontCss(name) }}>${name === 'monospace' ? 'System monospace' : name}</span>
          <span className="set-font-sample" style=${{ fontFamily: fontCss(name) }} aria-hidden="true">0O il1 {}</span>
        </label>`;
      })}</div>
    </div>
    <div className="set-group set-steps">
      <${Stepper} label="size" value=${size} text=${size + ' px'} bounds=${SIZES} by=${1} />
      <${Stepper} label="line" value=${line} text=${line.toFixed(1)} bounds=${LINES} by=${0.1} />
    </div>
    <div className="set-group set-reset">
      <button type="button" className="vbtn" id="set-reset" aria-disabled=${kept ? null : 'true'}
        onClick=${function () { if (kept) editTerminal(null); }}>
        ${icon('back')}Reset to defaults</button>
      <span className="set-note">${kept ? 'Back to the look the terminal has without these settings.'
        : 'The terminal has its default look.'}</span>
    </div>`;
}

export function SettingsPanel() {
  if (!store.settings || !store.embedded) return null;     // drawn with the gear only (Header.js)
  const open = store.settingsOpen;
  return html`<section className="settings" id="settings" aria-labelledby="set-title" inert=${!open}>
    <div className="set-in">
      <h2 className="set-title" id="set-title">Settings</h2>
      <p className="set-lead">Kept for every map on this computer. The terminal on the left shows each change at once,
        and a terminal opened later starts with it.</p>
      <section className="set-sec" aria-labelledby="set-term-h">
        <h3 id="set-term-h">Terminal</h3>
        <${Terminal} />
      </section>
    </div>
  </section>`;
}
