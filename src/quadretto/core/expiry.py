"""Elementi della playlist scaduti per sempre: si tolgono.

È il plugin a dire quando un suo elemento non avrà più nulla da mostrare (`Plugin.expired`): il nucleo non conosce le
date dei singoli moduli. Ciò che ritorna (una ricorrenza) non scade.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import replace
from pathlib import Path

from .config import Config, PlaylistItem, load_config, update_config
from .registry import PluginRegistry
from .schema import validate_settings

log = logging.getLogger(__name__)


def _is_expired(registry: PluginRegistry, item: PlaylistItem, today: dt.date) -> bool:
    """Nel dubbio (plugin assente, impostazioni non valide, errore) l'elemento resta: cancellare non si annulla."""
    try:
        settings = validate_settings(registry.info(item.plugin).fields, item.settings)
        return registry.create(item.plugin).expired(settings, today)
    except Exception as error:  # un plugin difettoso non deve fermare il renderer
        log.warning("scadenza di %s non verificabile (%s)", item.id, type(error).__name__)
        return False


def remove_expired(registry: PluginRegistry, settings_path: Path, today: dt.date) -> list[str]:
    """Toglie dalla playlist gli elementi scaduti e restituisce i loro identificativi."""
    # Controllo senza blocco: di norma non c'è nulla da fare e non si scrive sulla SD.
    if not any(_is_expired(registry, item, today) for item in load_config(settings_path).items):
        return []
    removed: list[str] = []

    def drop(config: Config) -> Config:
        # Si ricontrolla con il blocco preso: nel frattempo la web può aver cambiato la data.
        removed.extend(item.id for item in config.items if _is_expired(registry, item, today))
        return replace(config, items=tuple(item for item in config.items if item.id not in removed))

    update_config(settings_path, drop)
    return removed
