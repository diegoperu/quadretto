"""Blocco esclusivo tra processi: due aggiornamenti contemporanei si contenderebbero il pannello."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .errors import AlreadyRunning

if os.name == "nt":
    import msvcrt

    def _lock(descriptor: int) -> None:
        msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
else:
    import fcntl

    def _lock(descriptor: int) -> None:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def shared_lock_file(path: Path, timeout: float = 10.0) -> Iterator[None]:
    """Blocco tra servizi con utenti diversi dello stesso gruppo: per prenderlo basta poter leggere il file.

    A differenza di `exclusive_lock` aspetta il proprio turno.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    # Niente collegamenti simbolici: la cartella è condivisa, e un servizio compromesso non deve poter far creare o
    # aprire all'altro un file altrove (CWE-59). O_NOFOLLOW non esiste su Windows (solo sviluppo).
    descriptor = os.open(path, os.O_RDONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o640)
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                _lock(descriptor)
                break
            except OSError as error:
                if time.monotonic() >= deadline:
                    raise AlreadyRunning("le impostazioni sono occupate, riprova") from error
                time.sleep(0.05)
        yield
    finally:
        os.close(descriptor)


@contextmanager
def exclusive_lock(path: Path) -> Iterator[None]:
    """Il blocco si libera da solo alla chiusura del processo, anche in caso di arresto improvviso."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        try:
            _lock(handle.fileno())
        except OSError as error:
            raise AlreadyRunning("un altro aggiornamento è in corso") from error
        yield
