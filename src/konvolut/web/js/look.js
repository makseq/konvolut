// The look of the terminal in the map window, as the settings panel keeps it: the parts without the page, so
// node can check them (tests/js/look_test.mjs). This module imports nothing.
//
// The settings come from the server ({terminal: {theme, background, fontFamily, fontSize, lineHeight}, defaults}; see
// settings.py): `terminal` holds what the owner chose, every key optional, `defaults` what the terminal has without
// it. The themes are web/terminal-themes.json ({default, themes: [{id, name, dark, colors}]}).

// the font families the panel offers, in this order, those the browser has (the system's monospace always)
export const FONTS = ['JetBrains Mono', 'DejaVu Sans Mono', 'Menlo', 'Consolas', 'Ubuntu Mono', 'Fira Code',
  'Source Code Pro', 'Cascadia Code', 'Liberation Mono', 'Noto Sans Mono', 'monospace'];
export const SIZES = [11, 24];         // px, in steps of 1 (settings.py's FONT_SIZES)
export const LINES = [1, 1.6];         // line height, in steps of 0.1 (settings.py's LINE_HEIGHTS)
// the backgrounds the panel offers besides the theme's own and a colour of the owner's choice (#rrggbb, settings.py)
export const BACKGROUNDS = ['#000000', '#111111', '#1e1e1e', '#1d2330', '#f7f7f5', '#ffffff'];

// the terminal's font for a family of the list: the family, then the system's monospace font (as settings.py)
export function fontCss(name) {
  return name === 'monospace' ? name : '"' + name + '", monospace';
}

export function themeOf(themes, id) {
  const list = themes && themes.themes || [];
  for (let i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
  return null;
}

// the theme in use: the one chosen, else the map's own palette (config.json's terminal_options, no id: no card of
// the panel is marked), else the default one
export function themeIn(s, themes) {
  const own = s.defaults.palette && typeof s.defaults.palette === 'object' ? { id: null, colors: s.defaults.palette } : null;
  return themeOf(themes, s.terminal.theme) || own || themeOf(themes, s.defaults.theme) || themeOf(themes, themes && themes.default);
}

// the family the panel marks: the one chosen, else the first of the default list (a CSS font-family list) the
// browser has, else the system's monospace
export function familyIn(s, available) {
  if (s.terminal.fontFamily) return s.terminal.fontFamily;
  const names = String(s.defaults.fontFamily || '').split(',').map(function (n) { return n.trim().replace(/^["']|["']$/g, ''); });
  for (let i = 0; i < names.length; i++) if (available.indexOf(names[i]) >= 0) return names[i];
  return 'monospace';
}

// numbers (the server sends numbers; a map's config.json may hold "17", which ttyd takes too)
export function sizeIn(s) { return Number(s.terminal.fontSize) || Number(s.defaults.fontSize) || 15; }
export function lineIn(s) { return Number(s.terminal.lineHeight) || Number(s.defaults.lineHeight) || 1; }

// one step of the size or the line height, within its bounds (a default from config.json outside them comes in)
export function step(value, dir, bounds, by) {
  const n = Math.round((value + dir * by) / by) * by;
  return Math.round(Math.min(bounds[1], Math.max(bounds[0], n)) * 10) / 10;
}

// what a terminal frame is sent ({konvolut: 'terminal-options', options}, ttyd_page.js): every key, so a key
// that goes back to its default (Reset) goes back in the terminal too
export function lookOf(s, themes) {
  const t = themeIn(s, themes), out = {};
  if (t) out.theme = s.terminal.background ? Object.assign({}, t.colors, { background: s.terminal.background }) : t.colors;
  const family = s.terminal.fontFamily ? fontCss(s.terminal.fontFamily) : s.defaults.fontFamily;
  if (typeof family === 'string') out.fontFamily = family;
  out.fontSize = sizeIn(s);
  out.lineHeight = lineIn(s);
  return out;
}

// Saves sent one at a time, only the latest edit made while one is on its way (send(value) returns a promise of
// the server's answer, adopt(answer) takes it while no newer edit was made). mark() is taken when a poll is sent
// and fresh(mark) says whether its answer may replace the page's settings: not when an edit or a save's answer
// came after the poll was sent (it may have read the file before the save), nor while a save is on its way.
export function makeSaver(send, adopt) {
  let ver = 0, edits = 0, busy = false, next = null, queued = false;
  function go(value) {
    busy = true;
    const mine = edits;
    Promise.resolve().then(function () { return send(value); })
      .then(function (res) { if (mine === edits && res) adopt(res); }, function () {})
      .then(function () {
        ver++;
        busy = false;
        if (queued) { queued = false; go(next); }
      });
  }
  return {
    edit: function (value) {
      ver++; edits++;
      if (busy) { next = value; queued = true; } else go(value);
    },
    mark: function () { return ver; },
    fresh: function (mark) { return mark === ver && !busy; },
  };
}
