"""Aggiungere, modificare ed eliminare le righe di un campo "elenco" di un elemento della playlist.

Una riga per volta: i moduli restano piccoli (bene sul telefono, e sotto il limite di parti per richiesta).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from flask import Blueprint, flash, redirect, render_template, request, url_for
from werkzeug.exceptions import NotFound

from ..core.config import Config, PlaylistItem
from ..core.errors import SettingsError
from ..core.preview import request_preview
from ..core.registry import PluginInfo
from ..core.schema import Field, validate_settings
from .forms import read_fields
from .lists import row_ref, stored_rows
from .services import services

blueprint = Blueprint("lists", __name__)
ROW_PREFIX = "r_"
_BASE = "/playlist/<item_id>/elenco/<key>"
_CHANGED = "Questa voce è cambiata nel frattempo: ricarica la pagina."


def _target(config: Config, item_id: str, key: str) -> tuple[PlaylistItem, PluginInfo, Field]:
    item = next((entry for entry in config.items if entry.id == item_id), None)
    info = services().registry.available().get(item.plugin) if item else None
    field = next((f for f in info.fields if f.key == key and f.type == "list"), None) if info else None
    if field is None:
        raise NotFound()
    return item, info, field


def _find(rows: list[dict[str, Any]], ref: str) -> int:
    found = next((n for n, row in enumerate(rows) if row_ref(row) == ref), None)
    if found is None:
        raise SettingsError(_CHANGED)
    return found


def _back(item_id: str):
    return redirect(url_for("playlist.item", item_id=item_id), code=303)


def _read_row(info: PluginInfo, field: Field) -> tuple[dict[str, Any], list[str]]:
    row, errors = read_fields(field.fields, request.form, ROW_PREFIX)
    if errors:
        return row, list(errors.values())
    alone = validate_settings(info.fields, {field.key: [row]})
    return row, services().registry.create(info.id).check(alone, services().now().date())


def _apply(item_id: str, key: str, change: Callable[[list], list], message: str):
    """Modifica le righe sotto il blocco delle impostazioni, poi chiede una nuova anteprima."""

    def update(config: Config) -> Config:
        item, _, field = _target(config, item_id, key)
        rows = field.validate(change(stored_rows(item, field)))
        updated = replace(item, settings={**item.settings, key: rows})
        return replace(config, items=tuple(updated if entry.id == item_id else entry for entry in config.items))

    try:
        services().settings.update(update)
    except SettingsError as error:
        flash(str(error), "errore")
    else:
        request_preview(services().config.data_dir, item_id)
        flash(message, "ok")
    return _back(item_id)


def _refused(problems: list[str]) -> None:
    for problem in problems:
        flash(problem, "errore")


@blueprint.post(_BASE)
def add(item_id: str, key: str):
    _, info, field = _target(services().settings.load(), item_id, key)
    row, problems = _read_row(info, field)
    if problems:
        _refused(problems)
        return _back(item_id)
    return _apply(item_id, key, lambda rows: [*rows, row], "Voce aggiunta.")


@blueprint.route(f"{_BASE}/<ref>", methods=["GET", "POST"])
def edit(item_id: str, key: str, ref: str):
    item, info, field = _target(services().settings.load(), item_id, key)
    if request.method != "POST":  # anche HEAD: solo POST passa dal controllo CSRF
        try:
            rows = stored_rows(item, field)
            row = rows[_find(rows, ref)]
        except SettingsError as error:
            flash(str(error), "errore")
            return _back(item_id)
        return render_template("elenco_voce.html", item=item, info=info, list_field=field, row=row, ref=ref,
                               prefix=ROW_PREFIX)
    row, problems = _read_row(info, field)
    if problems:
        _refused(problems)
        return redirect(url_for("lists.edit", item_id=item_id, key=key, ref=ref), code=303)

    def swap(rows: list) -> list:
        position = _find(rows, ref)
        return [*rows[:position], row, *rows[position + 1:]]

    return _apply(item_id, key, swap, "Voce salvata.")


@blueprint.post(f"{_BASE}/<ref>/elimina")
def remove(item_id: str, key: str, ref: str):
    def drop(rows: list) -> list:
        position = _find(rows, ref)
        return [*rows[:position], *rows[position + 1:]]

    return _apply(item_id, key, drop, "Voce eliminata.")
