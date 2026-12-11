"""Oggetti condivisi dalle pagine, creati una volta all'avvio dell'applicazione."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from flask import current_app

from ..core.config import Config, load_config, save_config
from ..core.paths import plugin_data_dir
from ..core.registry import PluginRegistry
from ..core.runner import SETTINGS_FILE, STATE_FILE
from ..core.state import State, load_state
from ..plugins.photos.library import PhotoLibrary
from .auth import LoginThrottle, PasswordStore, SessionStore
from .config import WebConfig
from .thumbnails import Thumbnails

EXTENSION_KEY = "quadretto"


class ConfigStore:
    """Leggi-modifica-scrivi delle impostazioni, una modifica alla volta (più richieste web in parallelo)."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def load(self) -> Config:
        return load_config(self._path)

    def update(self, change: Callable[[Config], Config]) -> Config:
        with self._lock:
            updated = change(load_config(self._path))
            save_config(self._path, updated)
            return updated


@dataclass(frozen=True)
class Services:
    config: WebConfig
    settings: ConfigStore
    registry: PluginRegistry
    passwords: PasswordStore
    sessions: SessionStore
    throttle: LoginThrottle
    photos: PhotoLibrary
    thumbnails: Thumbnails
    clock: Callable[[], datetime]

    def state(self) -> State:
        return load_state(self.config.data_dir / STATE_FILE)

    def now(self) -> datetime:
        return self.clock()


def build_services(config: WebConfig, **overrides) -> Services:
    """`overrides` sostituisce singoli servizi (nei test: orologio, hasher veloce)."""
    defaults = dict(
        config=config,
        settings=ConfigStore(config.data_dir / SETTINGS_FILE),
        registry=PluginRegistry(),
        passwords=PasswordStore(config.web_dir / "password"),
        sessions=SessionStore(config.web_dir / "sessions.json"),
        throttle=LoginThrottle(),
        photos=PhotoLibrary(plugin_data_dir(config.data_dir, "photos")),
        thumbnails=Thumbnails(config.web_dir / "thumbnails"),
        clock=lambda: datetime.now().astimezone(),
    )
    defaults.update(overrides)
    return Services(**defaults)


def services() -> Services:
    return current_app.extensions[EXTENSION_KEY]

