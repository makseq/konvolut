"""Konvolut's own settings, the same for every map on the computer: for now the look of the terminal in the map
window (its colour theme, its background, font, size and line height), chosen in the page's settings panel (the gear in the
header).

They are kept in one file, settings.json in BASE (config.py; the folder of all maps), or in the file
$KONVOLUT_SETTINGS names (tests and throwaway servers set it): Instance.settings_path. Every map server reads it,
again whenever it changed (Cached), and gives it to its page with the map's state, so a change made in one map
window reaches the pages of the other maps with their next poll. POST /api/settings writes it. A ttyd started
later starts with the look it keeps (ttyd_options, used by desktop.ttyd_argv).

  {"terminal": {"theme": "<the id of a theme of web/terminal-themes.json>", "background": "#rrggbb",
                "fontFamily": "<a font family>", "fontSize": <11 to 24>, "lineHeight": <1.0 to 1.6>}}

"background" replaces the background of whichever theme the terminal has (missing: the theme's own).

Every key is optional (missing: the default, that is config.json's terminal_options over config.TERMINAL_OPTIONS,
and ttyd's own theme); unknown keys and bad values are dropped when the file is read. The page sends the theme's
id, never its colours: the colours are kept once, in web/terminal-themes.json, which the page reads too.
"""
import json
import math
import os
import re

from .config import WEB_DIR
from .storage import atomic_write, file_sig

THEMES_PATH = os.path.join(WEB_DIR, 'terminal-themes.json')
FONT_SIZES = (11, 24)          # the panel's stepper, in px
LINE_HEIGHTS = (1.0, 1.6)      # in steps of 0.1 in the panel
# a family's name as the panel lists it (no quotes, no commas: the terminal gets it as '"<name>", monospace')
FAMILY = re.compile(r'[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}\Z')
BACKGROUND = re.compile(r'#[0-9A-Fa-f]{6}\Z')   # as the panel's colour field gives it
KEYS = ('theme', 'background', 'fontFamily', 'fontSize', 'lineHeight')

_themes = None


def themes():
    """(the id of the default theme, {theme id: its colours}) from web/terminal-themes.json, read once."""
    global _themes
    if _themes is None:
        with open(THEMES_PATH, encoding='utf-8') as f:
            data = json.load(f)
        _themes = (data['default'], {t['id']: dict(t['colors']) for t in data['themes']})
    return _themes


def _number(v):
    # an int is compared as it is: math.isfinite would turn a huge one into a float and overflow
    if isinstance(v, bool):
        return False
    return isinstance(v, int) or (isinstance(v, float) and math.isfinite(v))


def _good(key, v):
    if key == 'theme':
        return isinstance(v, str) and v in themes()[1]
    if key == 'background':
        return isinstance(v, str) and bool(BACKGROUND.match(v))
    if key == 'fontFamily':
        return isinstance(v, str) and bool(FAMILY.match(v))
    if key == 'fontSize':
        return _number(v) and v == int(v) and FONT_SIZES[0] <= v <= FONT_SIZES[1]
    return _number(v) and LINE_HEIGHTS[0] <= round(v, 2) <= LINE_HEIGHTS[1]


def _value(key, v):
    if key == 'fontSize':
        return int(v)
    if key == 'lineHeight':
        return round(float(v), 2)
    return v


def bad_keys(terminal):
    """The known keys of a terminal object whose values are not good."""
    return [k for k in KEYS if k in terminal and not _good(k, terminal[k])]


def clean(data):
    """The settings with only the known keys whose values are good: {'terminal': {...}}."""
    term = data.get('terminal') if isinstance(data, dict) else None
    if not isinstance(term, dict):
        return {'terminal': {}}
    return {'terminal': {k: _value(k, term[k]) for k in KEYS if k in term and _good(k, term[k])}}


def read(path):
    """The settings kept in the file, cleaned; none ({'terminal': {}}) when it is missing or cannot be read."""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {'terminal': {}}
    return clean(data)


def write(path, data):
    """Writes the settings, cleaned, in one step (a temporary file renamed over the old one). Returns them."""
    s = clean(data)
    atomic_write(path, json.dumps(s, indent=1) + '\n')
    return s


def font_css(name):
    """The terminal's fontFamily for a family of the panel: the family, then the system's monospace font."""
    return name if name == 'monospace' else '"%s", monospace' % name


def ttyd_options(s, own=None):
    """The ttyd client options of the kept look, for a ttyd that starts now: the theme as its colours. `own` is the
    theme of the map's config.json terminal_options, which a kept background alone goes over."""
    term = s['terminal']
    opts = {}
    if 'theme' in term:
        opts['theme'] = themes()[1][term['theme']]
    if 'background' in term:
        base = opts.get('theme') or option_palette(own) or themes()[1][themes()[0]]
        opts['theme'] = dict(base, background=term['background'])
    if 'fontFamily' in term:
        opts['fontFamily'] = font_css(term['fontFamily'])
    for key in ('fontSize', 'lineHeight'):
        if key in term:
            opts[key] = term[key]
    return opts


def option_number(v):
    """A number of config.json's terminal_options (ttyd takes "17" as well as 17) as a number; None if it is none."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    try:
        f = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(f):
        return None
    return int(f) if f == int(f) else f


# the colours a terminal frame takes (ttyd_page.js: COLOR, THEME_KEYS, and a theme needs its background and text)
COLOR = re.compile(r'#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})\Z')
THEME_KEYS = ('foreground', 'background', 'cursor', 'cursorAccent', 'selectionBackground', 'selectionForeground',
              'selectionInactiveBackground', 'black', 'red', 'green', 'yellow', 'blue', 'magenta', 'cyan', 'white',
              'brightBlack', 'brightRed', 'brightGreen', 'brightYellow', 'brightBlue', 'brightMagenta', 'brightCyan',
              'brightWhite')


def option_palette(v):
    """The colours of a theme in config.json's terminal_options (an object, or its JSON text) as a terminal frame
    takes them (ttyd_page.js): the known keys whose colours are #hex; None when there is no background and text
    colour among them, so the page never sends a palette the frames would refuse."""
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return None
    if not isinstance(v, dict):
        return None
    out = {k: v[k] for k in THEME_KEYS if isinstance(v.get(k), str) and COLOR.match(v[k])}
    return out if 'background' in out and 'foreground' in out else None


class Cached:
    """The settings of one file, read again only when the file changed (the server reads them on every poll)."""

    def __init__(self, path):
        self.path = path
        self._sig = None
        self._value = None

    def get(self):
        sig = file_sig(self.path)
        if sig != self._sig or self._value is None:
            self._value, self._sig = read(self.path), sig
        return self._value
