"""The recovery file: unsaved work on disk, for the start after a crash.
Qt-free.

Every running copy of the program has a file of its own in the settings
folder, ``recovery-<name>.json``, and holds a lock on ``recovery-<name>.lock``
beside it. The system releases the lock when the program ends in any way, so a
recovery file whose lock can be taken belongs to a copy that is gone.

A thread does the writing. write() waits for it only for a moment: a ring is
normally on disk before the next one can be read, and a disk that hangs never
stops a reading.
"""
import glob
import json
import logging
import os
import tempfile
import threading
import time
import uuid

logger = logging.getLogger(__name__)

PREFIX = 'recovery-'
VERSION = 1
WAIT = 0.1              # seconds write() waits for the disk

try:
    import msvcrt
except ImportError:
    msvcrt = None
    import fcntl


class Busy(Exception):
    """Another running copy holds the lock."""


class Lock:
    """An exclusive lock on a file, released when the process ends."""

    def __init__(self, path):
        self.path = path
        self._handle = open(path, 'a+b')
        try:
            if msvcrt:
                self._handle.seek(0)
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(self._handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                # another copy may have removed the file in between
                if not os.path.exists(path) or not os.path.samestat(
                        os.fstat(self._handle.fileno()), os.stat(path)):
                    raise Busy(path)
        except (BlockingIOError, PermissionError) as err:
            self._handle.close()
            raise Busy(path) from err
        except BaseException:
            self._handle.close()
            raise

    def release(self, remove=False):
        if self._handle.closed:
            return
        if remove and not msvcrt:
            _remove(self.path)          # while nobody else can hold it
        if msvcrt:
            try:
                self._handle.seek(0)
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        self._handle.close()
        if remove and msvcrt:
            _remove(self.path)          # Windows deletes no open file


def _remove(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError as err:
        logger.warning("cannot remove %s: %s", path, err)


def _patiently(action, *args):
    """A virus scanner may hold a new file for a moment (Windows)."""
    for attempt in range(5):
        try:
            return action(*args)
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05)


def _drop(path):
    """Remove a recovery file whose content is saved or rejected. If it
    cannot be removed it is at least marked, so that nobody is offered old
    work."""
    try:
        _patiently(os.remove, path)
    except FileNotFoundError:
        pass
    except OSError as err:
        logger.warning("cannot remove %s: %s", path, err)
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump({'version': VERSION, 'finished': True}, handle)


def _plain(value):
    """numpy numbers as Python ones."""
    return value.item() if hasattr(value, 'item') else str(value)


def _replace(path, text):
    """Write `text` to `path` so that a complete file is there at any time."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.ldb-',
                               suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        _patiently(os.replace, tmp, path)
    except BaseException:
        _remove(tmp)
        raise


class RecoveryFile:
    """The recovery file of this running copy."""

    def __init__(self, folder):
        self.path = os.path.join(folder,
                                 PREFIX + uuid.uuid4().hex[:12] + '.json')
        self.error = None               # why the last write failed
        self._lock = None
        self._thread = None
        self._changed = threading.Condition()
        self._wanted = self._done = 0   # numbers of the states
        self._text = None               # None: no file wanted
        self._closing = False

    def write(self, state):
        """Replace the content. False when it is not on disk (yet); `error`
        then says why, if that is known."""
        text = json.dumps(dict(state, version=VERSION), ensure_ascii=False,
                          default=_plain)
        return self._submit(text)

    def clear(self):
        """Nothing unsaved is left: remove the file."""
        if self._wanted == 0:
            return True                 # nothing was ever written
        return self._submit(None)

    def _submit(self, text):
        with self._changed:
            if self._closing:
                return False
            behind = self._done < self._wanted
            if self._wanted and text == self._text and not self.error:
                return not behind
            self._text = text
            self._wanted += 1
            number = self._wanted
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._work, name='recovery', daemon=True)
                self._thread.start()
            self._changed.notify_all()
            # a disk that is already late is not waited for again
            if not behind:
                self._changed.wait_for(lambda: self._done >= number, WAIT)
            return self._done >= number and self.error is None

    def _work(self):
        while True:
            with self._changed:
                self._changed.wait_for(
                    lambda: self._done < self._wanted or self._closing)
                if self._done >= self._wanted:
                    return
                number, text = self._wanted, self._text
            error = None
            try:
                if text is None:
                    _drop(self.path)
                else:
                    if self._lock is None:
                        self._lock = Lock(self.path[:-5] + '.lock')
                    _replace(self.path, text)
            except Exception as err:
                logger.warning("recovery file: %s", err)
                error = err
            with self._changed:
                self._done, self.error = number, error
                self._changed.notify_all()

    def close(self):
        """End of the program: finish what is waiting and give up the lock.
        The file stays unless clear() came first."""
        with self._changed:
            self._closing = True
            self._changed.notify_all()
        if self._thread is not None:
            self._thread.join(2)
        if self._text is None and self.error is not None:
            try:
                _drop(self.path)
            except OSError as err:
                logger.warning("recovery file: %s", err)
        if self._lock is not None:
            self._lock.release(remove=not os.path.exists(self.path))
            self._lock = None


class Orphan:
    """The recovery file of a copy that is no longer running, locked so that
    no other copy offers it at the same time."""

    def __init__(self, path):
        self.path = path
        self._lock = Lock(path[:-5] + '.lock')
        try:
            with open(path, encoding='utf-8') as handle:
                self.state = json.load(handle)
            if self.state['version'] != VERSION:
                raise ValueError('version %r' % self.state['version'])
        except BaseException:
            self._lock.release()
            raise

    def keep(self):
        """Decide later."""
        self._lock.release()

    def discard(self):
        try:
            _drop(self.path)
        except OSError as err:
            logger.warning("recovery file: %s", err)
        self._lock.release(remove=True)


def orphans(folder, own=None, damaged=None):
    """Recovery files left by copies that ended without saving, the newest
    first. Those in use are skipped; the paths of damaged ones are added to
    the list `damaged`."""
    def age(path):
        try:
            return -os.path.getmtime(path)
        except OSError:
            return 0
    pattern = os.path.join(glob.escape(folder), PREFIX + '*.json')
    for path in sorted(glob.glob(pattern), key=age):
        if path == own:
            continue
        try:
            orphan = Orphan(path)
            if orphan.state.get('finished'):
                orphan.discard()
                continue
            yield orphan
        except (Busy, FileNotFoundError):
            continue
        except Exception as err:
            logger.warning("cannot read the recovery file %s: %s", path, err)
            if damaged is not None:
                damaged.append(path)
