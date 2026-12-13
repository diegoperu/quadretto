"""Anteprime degli elementi della playlist (D35 = A).

La web non esegue il codice dei plugin e non ha rete: chiede un'anteprima creando un file vuoto
`preview-requests/<id>`. Un'unità systemd `.path` avvia allora un servizio isolato (come il renderer, ma senza
schermo) che disegna l'elemento con le impostazioni salvate e scrive `previews/<id>.png` più `previews/<id>.json`
(ora ed eventuale errore). L'anteprima non tocca il pannello, non cambia lo stato e non fa avanzare la rotazione.
"""

from __future__ import annotations

import datetime as dt
import logging
import random
from dataclasses import dataclass
from pathlib import Path

from .config import ITEM_ID_PATTERN, MAX_ITEMS, Config, load_config
from .errors import NothingToShow, QuadrettoError
from .jsonfile import read_json, write_atomic, write_json
from .registry import PluginRegistry
from .runner import SETTINGS_FILE, STATE_FILE, render_item
from .state import load_state

REQUESTS_DIR = "preview-requests"
PREVIEWS_DIR = "previews"
MAX_STATUS_BYTES = 4096
MAX_ERROR_LENGTH = 300
REQUEST_MODE = 0o640

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PreviewStatus:
    made_at: dt.datetime | None  # ultima anteprima (riuscita o no)
    error: str | None
    pending: bool
    has_image: bool


def _check_id(item_id: str) -> str:
    if not ITEM_ID_PATTERN.fullmatch(item_id):
        raise ValueError("identificativo dell'elemento non valido")
    return item_id


def image_path(data_dir: Path, item_id: str) -> Path:
    return data_dir / PREVIEWS_DIR / f"{_check_id(item_id)}.png"


def _status_path(data_dir: Path, item_id: str) -> Path:
    return data_dir / PREVIEWS_DIR / f"{_check_id(item_id)}.json"


def request_preview(data_dir: Path, item_id: str) -> None:
    """Chiede l'anteprima. Un file vuoto creato in un colpo solo: niente temporanei che il servizio veda a metà."""
    folder = data_dir / REQUESTS_DIR
    folder.mkdir(exist_ok=True)
    (folder / _check_id(item_id)).touch(mode=REQUEST_MODE, exist_ok=True)


def _read_made_at(data_dir: Path, item_id: str) -> tuple[dt.datetime | None, str | None]:
    path = _status_path(data_dir, item_id)
    try:
        data = read_json(path, MAX_STATUS_BYTES)
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError):
        log.warning("stato dell'anteprima di %s illeggibile", item_id)
        return None, None
    if not isinstance(data, dict):
        return None, None
    made_at, error = data.get("made_at"), data.get("error")
    try:
        stamp = dt.datetime.fromisoformat(made_at) if isinstance(made_at, str) else None
    except ValueError:
        stamp = None
    if stamp is not None and stamp.tzinfo is None:
        stamp = None
    if not (error is None or (isinstance(error, str) and len(error) <= MAX_ERROR_LENGTH)):
        error = "anteprima non riuscita"
    return stamp, error


def read_status(data_dir: Path, item_id: str) -> PreviewStatus:
    made_at, error = _read_made_at(data_dir, item_id)
    return PreviewStatus(
        made_at=made_at,
        error=error,
        pending=(data_dir / REQUESTS_DIR / _check_id(item_id)).exists(),
        has_image=image_path(data_dir, item_id).is_file(),
    )


def _take_requests(data_dir: Path) -> list[str]:
    """Toglie tutte le richieste PRIMA di disegnare: se il disegno fallisce, l'unità .path non riparte all'infinito."""
    folder = data_dir / REQUESTS_DIR
    if not folder.is_dir():
        return []
    taken: list[str] = []
    for entry in sorted(folder.iterdir()):
        name = entry.name
        entry.unlink(missing_ok=True)
        if ITEM_ID_PATTERN.fullmatch(name) and name not in taken and len(taken) < MAX_ITEMS:
            taken.append(name)
        else:
            log.warning("richiesta di anteprima ignorata: nome non valido")
    return taken


def _prune(data_dir: Path, config: Config) -> None:
    """Toglie le anteprime degli elementi non più in playlist (la web non può cancellare in questa cartella)."""
    folder = data_dir / PREVIEWS_DIR
    if not folder.is_dir():
        return
    known = {item.id for item in config.items}
    for entry in folder.iterdir():
        if entry.suffix in (".png", ".json") and entry.stem not in known:
            entry.unlink(missing_ok=True)


def _message(error: Exception) -> str:
    if isinstance(error, NothingToShow):
        return f"In questo momento non c'è nulla da mostrare ({error})."[:MAX_ERROR_LENGTH]
    if isinstance(error, QuadrettoError):
        return str(error)[:MAX_ERROR_LENGTH]
    return "Errore interno del modulo (i dettagli sono nel registro del sistema)."


def make_previews(registry: PluginRegistry, data_dir: Path, now: dt.datetime, rng: random.Random) -> int:
    """Disegna le anteprime richieste; restituisce quante sono riuscite."""
    requested = _take_requests(data_dir)
    config = load_config(data_dir / SETTINGS_FILE)
    _prune(data_dir, config)
    state = load_state(data_dir / STATE_FILE)
    items = {item.id: item for item in config.items}
    made = 0
    for item_id in requested:
        item = items.get(item_id)
        if item is None:
            continue
        error: str | None = None
        try:
            image, _ = render_item(registry, data_dir, item, config, state, now, rng, preview=True)
        except Exception as failure:  # un plugin difettoso non deve impedire le altre anteprime
            if not isinstance(failure, NothingToShow):
                log.exception("anteprima di %s (%s) non riuscita", item.id, item.plugin)
            error = _message(failure)
            # Un'immagine vecchia accanto a un errore nuovo confonderebbe: si toglie.
            image_path(data_dir, item_id).unlink(missing_ok=True)
        else:
            write_atomic(image_path(data_dir, item_id), lambda handle: image.save(handle, format="PNG"))
            made += 1
        write_json(_status_path(data_dir, item_id), {"made_at": now.isoformat(), "error": error})
    return made
