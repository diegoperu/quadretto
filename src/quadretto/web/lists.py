"""Campi "elenco" dei plugin: cosa mostrare e come riconoscere una riga. Nessun codice specifico di un plugin."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..core.config import PlaylistItem
from ..core.errors import SettingsError
from ..core.registry import PluginInfo, PluginRegistry
from ..core.schema import Field


@dataclass(frozen=True)
class Row:
    ref: str
    title: str
    detail: str


@dataclass(frozen=True)
class ListSection:
    field: Field
    rows: tuple[Row, ...]
    full: bool
    error: str | None = None


def row_ref(row: Mapping[str, Any]) -> str:
    """Riconosce la riga dal contenuto e non dalla posizione: con due telefoni aperti non si tocca quella sbagliata."""
    canonical = json.dumps(row, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def stored_rows(item: PlaylistItem, field: Field) -> list[dict[str, Any]]:
    """Le righe salvate, validate; `SettingsError` se il file è stato guastato a mano."""
    return field.validate(item.settings.get(field.key, field.default))


def list_sections(registry: PluginRegistry, item: PlaylistItem, info: PluginInfo) -> list[ListSection]:
    sections = []
    for field in info.fields:
        if field.type != "list":
            continue
        try:
            rows = stored_rows(item, field)
        except SettingsError as error:
            sections.append(ListSection(field, (), True, str(error)))
            continue
        plugin = registry.create(info.id)
        described = sorted(((plugin.describe_row(field.key, row), row_ref(row)) for row in rows),
                           key=lambda entry: entry[0][0])
        sections.append(ListSection(
            field, tuple(Row(ref, title, detail) for (_, title, detail), ref in described),
            len(rows) >= field.max_items,
        ))
    return sections
