"""A stand-in for Claude Code's input box in a tmux pane, for the tests only. It draws what the map looks for:
a rule, the prompt sign with a no-break space and the text typed so far (a dim suggestion while there is
none), more rows of the text, and a closing rule; above them an old message drawn with a normal space. A
bracketed paste keeps its line breaks; Enter writes the text as one JSON line to OUT and empties the box;
Ctrl+U empties it. MODE is a file read again and again: "dialog" draws a question instead of the box (an
Enter there is written as an answer); "dialog-after-paste" opens that question as a paste ends;
"typed-after-paste" adds the owner's own words as a paste ends.

usage: fake_claude.py OUT MODE
"""
import codecs
import json
import os
import re
import select
import sys
import tty

OUT, MODE = sys.argv[1], sys.argv[2]
PROMPT, RULE = '\u276f\u00a0', '\u2500' * 30
ESC_SEQ = re.compile(r'\x1b(?:\[[0-9;?]*[ -/]*[@-~]|[^\[])')


def mode():
    try:
        with open(MODE, encoding='utf-8') as f:
            return f.read().strip()
    except OSError:
        return ''


def record(**event):
    with open(OUT, 'a', encoding='utf-8') as f:
        f.write(json.dumps(event) + '\n')


def draw(buf, dialog):
    rows = ['Fake session', '\u276f an old message of the owner', '']
    if dialog:
        rows += ['Which colour do you prefer?', '\u276f 1. Green', '  2. Blue', '  3. Type something.']
    else:
        lines = buf.split('\n')
        rows += [RULE, PROMPT + (lines[0] if buf else '\x1b[2mTry "fix the tests"\x1b[22m')]
        rows += ['  ' + line for line in lines[1:]] + [RULE]
    os.write(1, ('\x1b[H\x1b[2J' + '\r\n'.join(rows)).encode('utf-8'))


def main():
    tty.setraw(0)
    os.write(1, b'\x1b[?1049h\x1b[?2004h')       # the alternate screen, bracketed paste on
    dec = codecs.getincrementaldecoder('utf-8')('replace')
    data, buf, pasting, opened, shown = '', '', False, False, None
    while True:
        if select.select([0], [], [], 0.05)[0]:
            chunk = os.read(0, 65536)
            if not chunk:
                return
            data += dec.decode(chunk)
        m = mode()
        while data:
            if pasting:
                end = data.find('\x1b[201~')
                if end < 0:
                    break
                buf += data[:end].replace('\r\n', '\n').replace('\r', '\n')
                data, pasting = data[end + 6:], False
                opened = opened or m == 'dialog-after-paste'
                buf += ' and more' if m == 'typed-after-paste' else ''
            elif data.startswith('\x1b[200~'):
                data, pasting = data[6:], True
            elif data.startswith('\x1b'):
                e = ESC_SEQ.match(data)
                if not e:
                    break                           # the rest of the sequence is still on its way
                data = data[e.end():]
            else:
                ch, data = data[0], data[1:]
                if ch == '\r' and (opened or m == 'dialog'):
                    record(answer=buf)
                elif ch == '\r':
                    record(message=buf)
                    buf = ''
                elif ch == '\x15':
                    buf = ''
                elif ch >= ' ':
                    buf += ch
        state = (buf, opened or m == 'dialog')
        if state != shown:
            draw(*state)
            shown = state


if __name__ == '__main__':
    sys.exit(main())
