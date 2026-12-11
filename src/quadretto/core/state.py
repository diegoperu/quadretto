"""Memoria tra un'esecuzione e l'altra del renderer (`state.json`). È ricostruibile: se è guasta si riparte."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .jsonfile import read_json, write_json

MAX_STATE_BYTES = 4 * 1024 * 1024

log = logging.getLogger(__name__)


@dataclass
class State:
    current_item: str | None = None
    shown_at: datetime | None = None
    refreshed_at: datetime | None = None
    image_digest: str | None = None
    last_error: str | None = None
    plugin_state: dict[str, dict[str, Any]] = field(default_factory=dict)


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
    })
