"""Memoria tra un'esecuzione e l'altra del renderer (`state.json`). È ricostruibile: se è guasta si riparte."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

from .jsonfile import read_json, write_json

MAX_STATE_BYTES = 4 * 1024 * 1024
# La pagina "Ora" disegna la giornata: basta ricordare cosa è andato in onda da ieri.
HISTORY_SPAN = timedelta(hours=48)
MAX_HISTORY = 256

log = logging.getLogger(__name__)


class Aired(NamedTuple):
    at: datetime
    plugin: str


@dataclass
class State:
    current_item: str | None = None
    shown_at: datetime | None = None
    refreshed_at: datetime | None = None
    image_digest: str | None = None
    last_error: str | None = None
    plugin_state: dict[str, dict[str, Any]] = field(default_factory=dict)
    history: list[Aired] = field(default_factory=list)

    def record(self, moment: datetime, plugin: str) -> None:
        """Aggiunge ciò che va in onda ora; toglie il vecchio e ciò che risulta nel futuro (orologio tornato
        indietro)."""
        kept = [entry for entry in self.history if timedelta(0) <= moment - entry.at <= HISTORY_SPAN]
        self.history = [*kept[-(MAX_HISTORY - 1):], Aired(moment, plugin)]


def _text(value: Any) -> str | None:
    if value is not None and not isinstance(value, str):
        raise ValueError("testo atteso")
    return value


def _moment(value: Any) -> datetime | None:
    if value is None:
        return None
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("orario senza fuso")
    return moment


def _history(value: Any) -> list[Aired]:
    if not isinstance(value, list) or len(value) > MAX_HISTORY:
        raise ValueError("storia non valida")
    entries = []
    for at, plugin in value:
        moment = _moment(at)
        if moment is None or not isinstance(plugin, str):
            raise ValueError("storia non valida")
        entries.append(Aired(moment, plugin))
    return entries


def load_state(path: Path) -> State:
    try:
        raw = read_json(path, MAX_STATE_BYTES)
        plugin_state = raw["plugin_state"]
        if not isinstance(plugin_state, dict) or not all(isinstance(v, dict) for v in plugin_state.values()):
            raise ValueError("stato dei plugin non valido")
        return State(
            current_item=_text(raw["current_item"]),
            shown_at=_moment(raw["shown_at"]),
            refreshed_at=_moment(raw["refreshed_at"]),
            image_digest=_text(raw["image_digest"]),
            last_error=_text(raw["last_error"]),
            plugin_state=plugin_state,
            history=_history(raw.get("history", [])),  # assente negli stati salvati prima
        )
    except FileNotFoundError:
        return State()
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        log.warning("stato illeggibile (%s): riparto da zero", type(error).__name__)
        return State()


def save_state(path: Path, state: State) -> None:
    write_json(path, {
        "current_item": state.current_item,
        "shown_at": state.shown_at.isoformat() if state.shown_at else None,
        "refreshed_at": state.refreshed_at.isoformat() if state.refreshed_at else None,
        "image_digest": state.image_digest,
        "last_error": state.last_error,
        "plugin_state": state.plugin_state,
        "history": [[entry.at.isoformat(), entry.plugin] for entry in state.history],
    })
