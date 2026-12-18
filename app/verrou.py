"""One lock on the data folder, shared by the app and the veille's scripts.

The server holds it (with its own threading.Lock) around each read-modify-write of the data files,
and app/ajouter_offres.py holds it while it adds or updates offers. So a change made in the app while
the veille runs is never overwritten, and two offers never get the same id.

    from verrou import verrou
    with verrou():
        ...read, modify, write...

It is a fcntl.flock on <data folder>/.verrou (the data folder of chemins.py). Inside one process it is
re-entrant (a nested `with verrou()` in the same thread does not wait for itself). It gives up after a
timeout (VerrouOccupe) rather than hang forever behind a stuck process.
"""

from __future__ import annotations

import fcntl
import os
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chemins import DATA  # noqa: E402

TIMEOUT = 15.0                       # seconds; the veille's writes take well under a second
_thread_lock = threading.RLock()     # threads of one process queue here, not on the file
_held = {"fd": None, "depth": 0}


class VerrouOccupe(RuntimeError):
    """Another process (the veille, most likely) kept the data folder locked for too long."""


def chemin() -> Path:
    return DATA / ".verrou"


def _flock(fd: int, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise VerrouOccupe("les données sont en cours d'écriture par un autre programme (la veille ?) : "
                                   "réessaie dans un moment") from None
            time.sleep(0.05)


@contextmanager
def verrou(timeout: float = TIMEOUT):
    if not _thread_lock.acquire(timeout=timeout):
        raise VerrouOccupe("les données sont occupées : réessaie dans un moment")
    try:
        if _held["depth"] == 0:
            DATA.mkdir(parents=True, exist_ok=True)
            fd = os.open(chemin(), os.O_RDWR | os.O_CREAT, 0o600)
            try:
                _flock(fd, timeout)
            except BaseException:
                os.close(fd)
                raise
            _held["fd"] = fd
        _held["depth"] += 1
        try:
            yield
        finally:
            _held["depth"] -= 1
            if _held["depth"] == 0:
                fd, _held["fd"] = _held["fd"], None
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)
    finally:
        _thread_lock.release()


class Verrous:
    """A threading lock and the file lock together, usable as `with` or acquire()/release()
    (for code that takes a lock object, like entreprises.run(lock=...))."""

    def __init__(self, thread_lock):
        self.thread_lock = thread_lock
        self._cm = None

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        if not self.thread_lock.acquire(blocking, timeout):
            return False
        try:
            self._cm = verrou()
            self._cm.__enter__()
        except BaseException:
            self.thread_lock.release()
            raise
        return True

    def release(self) -> None:
        cm, self._cm = self._cm, None
        try:
            cm.__exit__(None, None, None)
        finally:
            self.thread_lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()
        return False
