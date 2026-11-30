// Added to ttyd's own page by `konvolut start` (desktop.py), for the terminal in the map window.
// ttyd's page keeps its terminal (xterm.js) in window.term; when that never appears (another ttyd
// version), this does nothing but hide the scrollbar, and the terminal works as without it.
//  - Shift+Enter sends a line feed (Ctrl+J), Claude Code's line break for any terminal; xterm.js would
//    send the same carriage return as for Enter. In a shell a line feed accepts the line like Enter.
//  - when tmux has copied a mouse selection it tells the terminal so (OSC 52, set-clipboard): a small
//    "Text copied" note shows for a moment. The clipboard program that tmux runs has the text already.
//  - typing or pasting always goes to the program: every key, paste and other text input sends a key of konvolut's own
//    first (tmux's User0, bound in desktop.py), which leaves tmux's copy mode (the view scrolled up with the
//    wheel, a selection that stays) and reaches no program otherwise. Before every one, with nothing
//    remembered: the page cannot see whether the pane is in copy mode, nor whether what it sent arrived. A
//    modifier key alone does not count, nor a Ctrl+Alt key or a tab key (the map's: switching topics leaves
//    the view where it is).
//  - the map's tab keys: Ctrl+Tab and Ctrl+Shift+Tab (the next and the previous tab above the terminal) and
//    Ctrl+Alt+1..9 (the tab at that place) go to the map page as a message, {konvolut: 'tab', step: 1 or -1}
//    or {konvolut: 'tab', index: n}, and the terminal gets nothing of them (xterm.js would send a Tab for
//    Ctrl+Tab and a back-tab for Ctrl+Shift+Tab). keys.js on the map page knows the same keys. Only in a
//    frame: a terminal page opened by itself has no map page to tell.
//  - xterm.js's scrollbar is hidden: tmux owns the history (it runs on the alternate screen, the wheel
//    scrolls tmux's copy mode), so that bar never moves. The client option scrollback is 0 (config.py,
//    TERMINAL_OPTIONS), and with it the fit addon gives the bar's width back to the text. ttyd fits the
//    terminal when its font options arrive, before scrollback does, and again only when the window changes
//    size: once scrollback is 0 this fits it once more, so the text takes that width from the start.
(function () {
  'use strict';
  var style = document.createElement('style');    // the scrollbar of xterm.js, which never moves
  style.textContent = '.xterm .xterm-viewport { scrollbar-width: none; }' +
    '.xterm .xterm-viewport::-webkit-scrollbar { display: none; }';
  document.head.appendChild(style);

  var LEAVE_COPY_MODE = '\x1b[9999~';
  var MODIFIERS = ['Shift', 'Control', 'Alt', 'AltGraph', 'Meta', 'OS', 'Super', 'Hyper', 'Fn', 'FnLock',
                   'CapsLock', 'NumLock', 'ScrollLock', 'Symbol', 'SymbolLock'];
  var tries = 0;
  var framed = window.parent !== window;

  // the message of a tab key for the map page, or null for every other key
  function tabMove(e) {
    if (!framed || e.metaKey || e.isComposing) return null;
    if (e.key === 'Tab' && e.ctrlKey && !e.altKey) return { konvolut: 'tab', step: e.shiftKey ? -1 : 1 };
    if (e.ctrlKey && e.altKey && !e.shiftKey && /^Digit[1-9]$/.test(e.code)) {
      return { konvolut: 'tab', index: Number(e.code.slice(5)) };
    }
    return null;
  }

  function wait() {
    var term = window.term;
    if (term && term.parser && typeof term.attachCustomKeyEventHandler === 'function') {
      setup(term);
    } else if (++tries < 1200) {           // a minute
      setTimeout(wait, 50);
    }
  }

  // one fit (ttyd fits on the window's resize event) as soon as scrollback is 0, for ten seconds at most
  function refit(term, left) {
    if (term.options && term.options.scrollback === 0) {
      window.dispatchEvent(new Event('resize'));
    } else if (left > 0) {
      setTimeout(function () { refit(term, left - 1); }, 50);
    }
  }

  function setup(term) {
    refit(term, 200);

    // to the program side, as typed keys go. typed: xterm.js treats it as the user's input (it drops its own
    // selection and shows the end of its screen); not for konvolut's own key, which goes out before keys that
    // type nothing too, such as the browser's copy of that selection
    function send(data, typed) {
      if (typeof term.input === 'function') {
        term.input(data, typed);
      } else {
        term._core.coreService.triggerDataEvent(data, typed);
      }
    }

    // capture listeners: they run before xterm.js's own, so the key of konvolut's own goes out first
    document.addEventListener('keydown', function (e) {
      if (MODIFIERS.indexOf(e.key) < 0 && !(e.ctrlKey && e.altKey) && !tabMove(e)) send(LEAVE_COPY_MODE, false);
    }, true);
    document.addEventListener('paste', function () { send(LEAVE_COPY_MODE, false); }, true);
    // text that comes with no key: dictation, an input method, the emoji picker
    document.addEventListener('beforeinput', function () { send(LEAVE_COPY_MODE, false); }, true);

    term.attachCustomKeyEventHandler(function (e) {
      var tab = tabMove(e);
      if (tab) {
        if (e.type === 'keydown') {
          e.preventDefault();               // and the browser does nothing with it either
          window.parent.postMessage(tab, '*');
        }
        return false;                       // xterm.js sends nothing for its keydown, keypress, keyup
      }
      if (e.key !== 'Enter' || !e.shiftKey || e.ctrlKey || e.altKey || e.metaKey ||
          e.isComposing || e.keyCode === 229) {
        return true;                        // every other key is xterm.js's
      }
      if (e.type === 'keydown') {
        e.preventDefault();                 // no keypress, no line break in xterm.js's input field
        send('\n', true);
      }
      return false;                         // xterm.js sends nothing for this key's keydown, keypress, keyup
    });

    var note = null, timer = null;
    function showCopied() {
      if (!note) {
        note = document.createElement('div');
        note.textContent = 'Text copied';
        note.setAttribute('role', 'status');
        note.style.cssText = 'position:fixed;left:50%;bottom:14px;transform:translateX(-50%);z-index:1000;' +
          'pointer-events:none;padding:4px 12px;border-radius:6px;background:rgba(70,70,70,0.92);color:#eee;' +
          'font:13px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif;box-shadow:0 1px 4px rgba(0,0,0,0.4);' +
          'transition:opacity 0.15s;opacity:0;display:none';
        document.body.appendChild(note);
      }
      clearTimeout(timer);
      note.style.display = 'block';
      void note.offsetWidth;                // start the fade-in from opacity 0
      note.style.opacity = '1';
      timer = setTimeout(function () {
        note.style.opacity = '0';
        timer = setTimeout(function () { note.style.display = 'none'; }, 150);
      }, 1300);
    }
    // OSC 52 ; selection ; base64 text (or "?", a question for the clipboard's contents). tmux's own has an
    // empty selection; one that a program passes through tmux (allow-passthrough) copies nothing here
    term.parser.registerOscHandler(52, function (data) {
      var i = data.indexOf(';');
      var text = i < 0 ? '' : data.slice(i + 1);
      if (i === 0 && text && text !== '?') showCopied();
      return true;
    });
  }

  wait();
})();
