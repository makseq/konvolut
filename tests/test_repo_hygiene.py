"""The repository is English only and carries nothing from anyone's machine: no non-ASCII
letters, no absolute home paths, no e-mail addresses, and no binary files except the pictures in docs/images/."""
import os
import re
import unicodedata

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {'.git', '__pycache__', '.pytest_cache', '.venv', 'build', 'dist'}
HOME_PATH = re.compile(r'/(?:home|Users)/[A-Za-z0-9_.-]+')
EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')


def repo_files():
    for root, dirs, files in os.walk(REPO):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            p = os.path.join(root, f)
            yield os.path.relpath(p, REPO), p


def text_of(p):
    with open(p, 'rb') as f:
        data = f.read()
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return None


def test_no_non_ascii_letters():
    bad = []
    for rel, p in repo_files():
        text = text_of(p)
        if text is None:
            continue
        for n, line in enumerate(text.split('\n'), 1):
            letters = [ch for ch in line if ord(ch) > 127 and unicodedata.category(ch).startswith('L')]
            if letters:
                bad.append('%s:%d: %s' % (rel, n, ''.join(letters[:10])))
    assert not bad, '\n'.join(bad[:50])


def test_no_home_paths_or_email_addresses():
    bad = []
    for rel, p in repo_files():
        text = text_of(p)
        if text is None:
            continue
        for n, line in enumerate(text.split('\n'), 1):
            for rx in (HOME_PATH, EMAIL):
                m = rx.search(line)
                if m:
                    bad.append('%s:%d: %s' % (rel, n, m.group(0)))
    assert not bad, '\n'.join(bad[:50])


IMAGES = ('.png', '.jpg', '.jpeg', '.gif', '.webp')


def test_no_binary_or_instance_files():
    for rel, p in repo_files():
        image = rel.startswith('docs' + os.sep + 'images' + os.sep) and rel.lower().endswith(IMAGES)
        assert text_of(p) is not None or image or rel.startswith('.git'), 'binary file in the repository: ' + rel
        assert os.path.basename(rel) not in ('state.json', 'config.json', 'visits.json'), 'instance data: ' + rel
