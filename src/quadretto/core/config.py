"""Impostazioni generali e playlist, salvate in `settings.json`.

Le impostazioni specifiche di un plugin restano un oggetto generico: le valida chi conosce il manifest del plugin.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .errors import SettingsError
from .jsonfile import read_json, write_json
from .lock import shared_lock_file
from .schema import Field, validate_settings

SETTINGS_VERSION = 1
MIN_DURATION_MINUTES = 15
MAX_DURATION_MINUTES = 24 * 60
MAX_ITEMS = 32
MAX_PLUGIN_SETTINGS = 32
MAX_SETTINGS_BYTES = 256 * 1024
# Seme con cui si mescola la playlist nell'ordine casuale: resta lo stesso finché non si salvano le opzioni.
SHUFFLE_SEEDS = 2**32

ITEM_ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
PLUGIN_ID_PATTERN = re.compile(r"[a-z][a-z0-9_]{1,31}")

ORDER_FIELDS = (Field(
    "order", "choice", "Ordine delle schermate", "sequential",
    choices=("sequential", "random"), choice_labels=("In ordine", "A caso"),
),)
NIGHT_PAUSE_FIELDS = (
    Field("enabled", "bool", "Pausa notturna", True),
    Field("start", "time", "Inizio pausa", "23:00"),
    Field("end", "time", "Fine pausa", "07:00"),
)
DISPLAY_FIELDS = (
    Field("saturation", "float", "Saturazione dei colori del pannello", 0.5, minimum=0, maximum=1),
    Field("color", "float", "Saturazione delle foto", 1.5, minimum=0, maximum=3),
    Field("contrast", "float", "Contrasto delle foto", 1.4, minimum=0.5, maximum=3),
    Field("brightness", "float", "Luminosità delle foto", 1.1, minimum=0.5, maximum=2),
    Field("sharpness", "float", "Nitidezza delle foto", 1.2, minimum=0, maximum=3),
    Field("upside_down", "bool", "Cornice capovolta", False),
)
ITEM_FIELDS = (
    Field("enabled", "bool", "Attivo", True),
    Field(
        "duration_minutes", "int", "Durata in minuti", 60,
        minimum=MIN_DURATION_MINUTES, maximum=MAX_DURATION_MINUTES,
    ),
)


@dataclass(frozen=True)
class NightPause:
    enabled: bool
    start: str
    end: str


@dataclass(frozen=True)
class DisplaySettings:
    saturation: float
    color: float
    contrast: float
    brightness: float
    sharpness: float
    upside_down: bool


@dataclass(frozen=True)
class PlaylistItem:
    id: str
    plugin: str
    enabled: bool
    duration_minutes: int
    settings: Mapping[str, Any]


@dataclass(frozen=True)
class Config:
    order: str
    night_pause: NightPause
    display: DisplaySettings
    items: tuple[PlaylistItem, ...]
    # Elemento da mostrare al primo cambio dopo la pausa notturna; vuoto = quello che tocca. L'identificativo di un
    # elemento poi tolto o scaduto resta senza effetto.
    wake_item: str = ""
    shuffle_seed: int = 0


def _parse_item(raw: Any) -> PlaylistItem:
    common_keys = {field.key for field in ITEM_FIELDS}
    if not isinstance(raw, Mapping) or not set(raw) <= common_keys | {"id", "plugin", "settings"}:
        raise SettingsError("elemento della playlist non valido")
    item_id, plugin = raw.get("id"), raw.get("plugin")
    if not isinstance(item_id, str) or not ITEM_ID_PATTERN.fullmatch(item_id):
        raise SettingsError("elemento della playlist: identificativo non valido")
    if not isinstance(plugin, str) or not PLUGIN_ID_PATTERN.fullmatch(plugin):
        raise SettingsError(f"elemento {item_id}: nome del plugin non valido")
    settings = raw.get("settings", {})
    if not isinstance(settings, Mapping) or len(settings) > MAX_PLUGIN_SETTINGS:
        raise SettingsError(f"elemento {item_id}: impostazioni del plugin non valide")
    common = validate_settings(ITEM_FIELDS, {key: raw[key] for key in common_keys if key in raw})
    return PlaylistItem(id=item_id, plugin=plugin, settings=dict(settings), **common)


def parse_config(raw: Any) -> Config:
    top_keys = {"version", "order", "night_pause", "display", "playlist", "wake_item", "shuffle_seed"}
    if not isinstance(raw, Mapping) or not set(raw) <= top_keys:
        raise SettingsError("file delle impostazioni non valido")
    version = raw.get("version")
    if type(version) is not int or version != SETTINGS_VERSION:
        raise SettingsError("versione delle impostazioni non supportata")
    playlist = raw.get("playlist", [])
    if not isinstance(playlist, list) or len(playlist) > MAX_ITEMS:
        raise SettingsError(f"la playlist deve avere al massimo {MAX_ITEMS} elementi")
    items = tuple(_parse_item(entry) for entry in playlist)
    if len({item.id for item in items}) != len(items):
        raise SettingsError("la playlist contiene identificativi ripetuti")
    order = validate_settings(ORDER_FIELDS, {"order": raw["order"]} if "order" in raw else {})["order"]
    wake_item = raw.get("wake_item", "")
    if not isinstance(wake_item, str) or (wake_item and not ITEM_ID_PATTERN.fullmatch(wake_item)):
        raise SettingsError("elemento del risveglio non valido")
    seed = raw.get("shuffle_seed", 0)
    if type(seed) is not int or not 0 <= seed < SHUFFLE_SEEDS:
        raise SettingsError("ordine casuale non valido")
    return Config(
        order=order,
        night_pause=NightPause(**validate_settings(NIGHT_PAUSE_FIELDS, raw.get("night_pause", {}))),
        display=DisplaySettings(**validate_settings(DISPLAY_FIELDS, raw.get("display", {}))),
        items=items,
        wake_item=wake_item,
        shuffle_seed=seed,
    )


def default_config() -> Config:
    return parse_config({"version": SETTINGS_VERSION})


def config_to_dict(config: Config) -> dict[str, Any]:
    return {
        "version": SETTINGS_VERSION,
        "order": config.order,
        "night_pause": asdict(config.night_pause),
        "display": asdict(config.display),
        "wake_item": config.wake_item,
        "shuffle_seed": config.shuffle_seed,
        "playlist": [
            {
                "id": item.id,
                "plugin": item.plugin,
                "enabled": item.enabled,
                "duration_minutes": item.duration_minutes,
                "settings": dict(item.settings),
            }
            for item in config.items
        ],
    }


def load_config(path: Path) -> Config:
    """File assente: impostazioni predefinite. File guasto: errore, senza sovrascriverlo."""
    try:
        raw = read_json(path, MAX_SETTINGS_BYTES)
    except FileNotFoundError:
        return default_config()
    except (OSError, ValueError, RecursionError) as error:
        raise SettingsError(f"impostazioni illeggibili ({type(error).__name__})") from error
    return parse_config(raw)


def save_config(path: Path, config: Config) -> None:
    data = config_to_dict(config)
    parse_config(data)
    write_json(path, data)


def update_config(path: Path, change: Callable[[Config], Config]) -> Config:
    """Leggi-modifica-scrivi sotto blocco: web e renderer scrivono lo stesso file."""
    with shared_lock_file(path.with_name(f"{path.name}.lock")):
        updated = change(load_config(path))
        save_config(path, updated)
        return updated
