"""Elenco dei plugin installati. Carica codice solo dalle sottocartelle del pacchetto dei plugin."""

from __future__ import annotations

import importlib
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import MAX_PLUGIN_SETTINGS, PLUGIN_ID_PATTERN
from .errors import PluginError, SettingsError
from .jsonfile import read_json
from .plugin import Plugin
from .schema import Field, parse_field

MANIFEST_NAME = "manifest.json"
MAX_MANIFEST_BYTES = 64 * 1024
_MANIFEST_KEYS = {"id", "name", "version", "description", "photographic", "settings"}

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PluginInfo:
    id: str
    name: str
    version: str
    description: str
    photographic: bool
    fields: tuple[Field, ...]


def _parse_manifest(raw: Any, plugin_id: str) -> PluginInfo:
    if not isinstance(raw, Mapping) or set(raw) != _MANIFEST_KEYS:
        raise PluginError("manifest: chiavi mancanti o in più")
    if raw["id"] != plugin_id:
        raise PluginError("manifest: l'id non coincide con il nome della cartella")
    for key, limit in (("name", 60), ("version", 20), ("description", 200)):
        if not isinstance(raw[key], str) or not 0 < len(raw[key]) <= limit:
            raise PluginError(f"manifest: campo {key} non valido")
    if type(raw["photographic"]) is not bool:
        raise PluginError("manifest: 'photographic' deve essere vero o falso")
    if not isinstance(raw["settings"], list) or len(raw["settings"]) > MAX_PLUGIN_SETTINGS:
        raise PluginError("manifest: elenco delle impostazioni non valido")
    fields = tuple(parse_field(entry) for entry in raw["settings"])
    if len({field.key for field in fields}) != len(fields):
        raise PluginError("manifest: chiavi delle impostazioni ripetute")
    return PluginInfo(
        id=plugin_id,
        name=raw["name"],
        version=raw["version"],
        description=raw["description"],
        photographic=raw["photographic"],
        fields=fields,
    )


class PluginRegistry:
    def __init__(self, package: str = "quadretto.plugins") -> None:
        self._package = package
        self._root = Path(importlib.import_module(package).__file__).parent
        self._infos: dict[str, PluginInfo] | None = None

    def available(self) -> dict[str, PluginInfo]:
        if self._infos is None:
            self._infos = self._discover()
        return dict(self._infos)

    def info(self, plugin_id: str) -> PluginInfo:
        found = self.available().get(plugin_id)
        if found is None:
            raise PluginError(f"plugin non installato: {plugin_id[:32]!r}")
        return found

    def create(self, plugin_id: str) -> Plugin:
        # info() garantisce che si importi solo un nome trovato nella cartella installata.
        self.info(plugin_id)
        module = importlib.import_module(f"{self._package}.{plugin_id}.plugin")
        instance = module.create_plugin()
        if not isinstance(instance, Plugin):
            raise PluginError(f"il plugin {plugin_id} non rispetta il contratto")
        return instance

    def _discover(self) -> dict[str, PluginInfo]:
        infos: dict[str, PluginInfo] = {}
        for entry in sorted(self._root.iterdir()):
            manifest = entry / MANIFEST_NAME
            if not PLUGIN_ID_PATTERN.fullmatch(entry.name) or not manifest.is_file():
                continue
            try:
                infos[entry.name] = _parse_manifest(read_json(manifest, MAX_MANIFEST_BYTES), entry.name)
            except (OSError, ValueError, RecursionError, SettingsError, PluginError) as error:
                # Un manifest guasto non deve impedire l'uso degli altri plugin.
                log.error("plugin %s ignorato: %s", entry.name, error)
        return infos
