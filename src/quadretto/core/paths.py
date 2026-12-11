"""Dove stanno i dati: un'unica cartella con impostazioni, stato e una sottocartella per plugin."""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_DATA_DIR = "/var/lib/quadretto"
DATA_DIR_VARIABLE = "QUADRETTO_DATA_DIR"
# Scritto dall'interfaccia web per "aggiorna ora"; lo consuma il renderer (avviato da un'unità systemd .path).
REFRESH_REQUEST_FILE = "refresh-request"


def default_data_dir() -> Path:
    return Path(os.environ.get(DATA_DIR_VARIABLE, DEFAULT_DATA_DIR))


def plugin_data_dir(data_dir: Path, plugin_id: str) -> Path:
    return data_dir / "plugins" / plugin_id
