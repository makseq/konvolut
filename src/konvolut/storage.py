"""Files shared by several programs (the server, the session commands, the hooks, a text editor).

Every read-modify-write of a card or of state.json holds one lock (a lock file in the run
folder), re-reads the file right before changing it and replaces it atomically
(temporary file + rename).
"""
import fcntl
import os
import threading
import time

from .errors import KonvolutError

_registry = {}
_registry_lock = threading.Lock()


def _slot(path):
    """(process-wide re-entrant lock, thread-local depth) for one lock file."""
    with _registry_lock:
        s = _registry.get(path)
        if s is None:
            s = _registry[path] = (threading.RLock(), threading.local())
        return s


class WriteLock:
    """Held around every read-modify-write. Works between processes (flock) and between
    threads; re-entrant within one thread."""

    def __init__(self, path, timeout=10.0):
        self.path = path
        self.timeout = timeout

    def __enter__(self):
        plock, tl = _slot(self.path)
        depth = getattr(tl, 'depth', 0)
        if depth:
            tl.depth = depth + 1
            return self
        plock.acquire()
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
            deadline = time.time() + self.timeout
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.time() > deadline:
                        os.close(fd)
                        raise KonvolutError('The cards have been busy with another program for more than %d seconds, '
                                            'try again.' % self.timeout)
                    time.sleep(0.02)
        except BaseException:
            plock.release()
            raise
        tl.fd = fd
        tl.depth = 1
        return self

    def __exit__(self, *exc):
        plock, tl = _slot(self.path)
        tl.depth -= 1
        if tl.depth == 0:
            try:
                fcntl.flock(tl.fd, fcntl.LOCK_UN)
            finally:
                os.close(tl.fd)
                plock.release()
        return False


def atomic_write(path, text, expect_sig=None):
    """With expect_sig, the file is replaced only if its signature is still expect_sig right before the
    replace (otherwise someone else has saved it meanwhile and nothing is written). True if written."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, '.%s.%d.%d.tmp' % (os.path.basename(path), os.getpid(), threading.get_ident()))
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    if expect_sig is not None and file_sig(path) != expect_sig:
        os.remove(tmp)
        return False
    os.replace(tmp, path)
    return True


def create_new(path, text):
    """Writes a file that must not exist yet: the whole text appears at once (a temporary file linked to the
    name, which fails if the name exists), and nothing is written if someone has created the file meanwhile
    (False then). On a file system without hard links the file is created exclusively and written in place."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, '.%s.%d.%d.tmp' % (os.path.basename(path), os.getpid(), threading.get_ident()))
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.link(tmp, path)
    except FileExistsError:
        return False
    except OSError:                       # no hard links here
        try:
            with open(path, 'x', encoding='utf-8') as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
        except FileExistsError:
            return False
    finally:
        os.remove(tmp)
    return True


def read_text(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read()
    except FileNotFoundError:
        return ''


def file_sig(path):
    """Changes whenever the file is written: mtime, size and inode; '' for a missing file."""
    try:
        s = os.stat(path)
        return '%d.%d.%d' % (s.st_mtime_ns, s.st_size, s.st_ino)
    except OSError:
        return ''


def read_settled(path, wait=1.0, quiet=0.03):
    """The text of a file nobody is saving right now. An editor that saves in place first empties
    the file and then writes it, one that saves by renaming removes it for a moment; a change made
    from such a read would wipe the card. So an empty, missing, still changing or just written file
    is read again until it has stayed the same for `quiet` seconds (at most `wait` seconds)."""
    deadline = time.time() + wait
    best = ''
    while True:
        sig = file_sig(path)
        text = read_text(path)
        if text and sig == file_sig(path):
            best = text
            try:
                age = time.time() - os.stat(path).st_mtime
            except OSError:
                age = -1.0
            if age >= quiet:
                return text
        if time.time() >= deadline:
            return best or text
        time.sleep(0.01)
