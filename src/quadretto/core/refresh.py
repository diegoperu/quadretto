"""La richiesta di «aggiorna ora» che la web lascia al renderer.

Il file può essere vuoto o contenere solo l'ora (formato precedente): richiesta semplice, si passa al prossimo
elemento. Oppure può chiedere un elemento preciso e, per quell'elemento, un contenuto preciso che decide il plugin
(per le foto: l'identificativo di una foto appena caricata). Il file sta nella cartella condivisa con la web: si legge
con un limite di dimensione, senza seguire collegamenti, e tutto ciò che non torna vale come richiesta semplice.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import ITEM_ID_PATTERN
from .jsonfile import write_atomic
from .paths import REFRESH_REQUEST_FILE

log = logging.getLogger(__name__)

MAX_REQUEST_BYTES = 512
SHOW_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}")


@dataclass(frozen=True)
class RefreshRequest:
    item: str | None = None
    show: str | None = None


def write_request(data_dir: Path, now: datetime, item: str | None = None, show: str | None = None) -> None:
    if item is not None and not ITEM_ID_PATTERN.fullmatch(item):
        raise ValueError("elemento non valido")
    if show is not None and (item is None or not SHOW_PATTERN.fullmatch(show)):
        raise ValueError("contenuto non valido")
    body = json.dumps({"at": now.isoformat(), "item": item, "show": show}).encode("ascii")
    write_atomic(data_dir / REFRESH_REQUEST_FILE, lambda handle: handle.write(body))


def _parse(raw: bytes) -> RefreshRequest:
    try:
        data = json.loads(raw.decode("ascii"))
    except (UnicodeDecodeError, ValueError):
        return RefreshRequest()  # vuoto o solo l'ora: richiesta semplice
    if not isinstance(data, dict):
        return RefreshRequest()
    item, show = data.get("item"), data.get("show")
    if not isinstance(item, str) or not ITEM_ID_PATTERN.fullmatch(item):
        return RefreshRequest()
    if not isinstance(show, str) or not SHOW_PATTERN.fullmatch(show):
        show = None
    return RefreshRequest(item, show)


def consume_request(data_dir: Path) -> RefreshRequest | None:
    """La richiesta in attesa, già tolta; None se non c'era. Va chiamata con il blocco del renderer preso."""
    path = data_dir / REFRESH_REQUEST_FILE
    try:
        # O_NOFOLLOW non esiste su Windows (solo sviluppo).
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return None
    except OSError as error:
        log.warning("richiesta di aggiornamento illeggibile (%s): vale come semplice", type(error).__name__)
        raw = b""
    else:
        with os.fdopen(descriptor, "rb") as handle:
            raw = handle.read(MAX_REQUEST_BYTES + 1)
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    return _parse(raw) if len(raw) <= MAX_REQUEST_BYTES else RefreshRequest()
