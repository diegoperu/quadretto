"""Pagina "Playlist": moduli in rotazione, durata e ordine, pausa notturna.

I moduli di impostazione dei plugin sono generati dallo schema del manifest: un plugin nuovo non tocca questo file.
"""

from __future__ import annotations

import secrets
from dataclasses import replace
from datetime import timedelta

from flask import Blueprint, flash, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.exceptions import NotFound

from ..core.config import (
    ITEM_FIELDS,
    MAX_ITEMS,
    NIGHT_PAUSE_FIELDS,
    ORDER_FIELDS,
    SHUFFLE_SEEDS,
    Config,
    NightPause,
    PlaylistItem,
)
from ..core.errors import PluginError, SettingsError
from ..core.preview import PreviewStatus, image_path, read_status, request_preview
from ..core.registry import PluginInfo
from ..core.schema import validate_settings
from .app import wants_json
from .forms import read_fields
from .lists import list_sections
from .services import services

blueprint = Blueprint("playlist", __name__)
PLUGIN_PREFIX = "s_"
# Tra due anteprime chieste col pulsante: il disegno occupa la CPU del Pi e il meteo chiama la rete.
PREVIEW_PAUSE = timedelta(seconds=15)
MAX_CHOICE_DETAIL = 30


def _item(config: Config, item_id: str) -> PlaylistItem:
    found = next((item for item in config.items if item.id == item_id), None)
    if found is None:
        raise NotFound()
    return found


def _done(message: str, target: str = "playlist.index", **values):
    flash(message, "ok")
    return redirect(url_for(target, **values), code=303)


def _rejected(errors: dict[str, str], target: str = "playlist.index", **values):
    for message in errors.values():
        flash(message, "errore")
    return redirect(url_for(target, **values), code=303)


def _detail(item: PlaylistItem, info: PluginInfo | None) -> str:
    """Il primo testo scritto nelle impostazioni, per distinguere due elementi dello stesso modulo."""
    for field in info.fields if info else ():
        value = item.settings.get(field.key)
        if field.type in ("string", "text") and isinstance(value, str) and value.strip():
            line = value.strip().splitlines()[0]
            return line if len(line) <= MAX_CHOICE_DETAIL else f"{line[:MAX_CHOICE_DETAIL - 1]}…"
    return ""


def _wake_choices(config: Config, plugins: dict[str, PluginInfo]) -> list[tuple[str, str]]:
    choices = []
    for number, item in enumerate(config.items, start=1):
        info = plugins.get(item.plugin)
        parts = (info.name if info else item.plugin, _detail(item, info), "" if item.enabled else "spento")
        choices.append((item.id, f"{number}. " + " · ".join(part for part in parts if part)))
    return choices


@blueprint.get("/playlist")
def index():
    app_services = services()
    config = app_services.settings.load()
    plugins = app_services.registry.available()
    return render_template(
        "playlist.html",
        config=config,
        wake_choices=_wake_choices(config, plugins),
        previews={item.id: read_status(app_services.config.data_dir, item.id) for item in config.items},
        plugins=plugins,
        max_items=MAX_ITEMS,
        order_fields=ORDER_FIELDS,
        pause_fields=NIGHT_PAUSE_FIELDS,
    )


@blueprint.post("/playlist/generale")
def general():
    order, errors = read_fields(ORDER_FIELDS, request.form)
    pause, pause_errors = read_fields(NIGHT_PAUSE_FIELDS, request.form, "pausa_")
    errors.update(pause_errors)
    if errors:
        return _rejected(errors)
    wake = request.form.get("risveglio")  # assente: resta la scelta salvata

    def save(config: Config) -> Config:
        if wake and wake not in {item.id for item in config.items}:
            raise SettingsError("Al risveglio: scegli un elemento della playlist.")
        # Ogni salvataggio rimescola l'ordine casuale.
        return replace(config, order=order["order"], night_pause=NightPause(**pause),
                       wake_item=config.wake_item if wake is None else wake,
                       shuffle_seed=secrets.randbelow(SHUFFLE_SEEDS))

    try:
        services().settings.update(save)
    except SettingsError as error:
        return _rejected({"risveglio": str(error)})
    return _done("Rotazione salvata.")


@blueprint.post("/playlist/aggiungi")
def add():
    app_services = services()
    plugin_id = request.form.get("plugin", "")
    try:
        info = app_services.registry.info(plugin_id)
    except PluginError:
        return _rejected({"plugin": "Modulo sconosciuto."})
    new_item = PlaylistItem(
        id=f"{info.id[:20]}-{secrets.token_hex(3)}".replace("_", "-"),
        plugin=info.id,
        enabled=True,
        duration_minutes=60,
        settings=validate_settings(
            info.fields, app_services.registry.create(info.id).initial_settings(app_services.now().date())
        ),
    )

    def append(config: Config) -> Config:
        if len(config.items) >= MAX_ITEMS:
            raise SettingsError(f"La playlist ha già {MAX_ITEMS} elementi.")
        return replace(config, items=(*config.items, new_item))

    try:
        app_services.settings.update(append)
    except SettingsError as error:
        return _rejected({"items": str(error)})
    request_preview(app_services.config.data_dir, new_item.id)
    return _done(f"Aggiunto: {info.name}. Controlla le sue impostazioni.", "playlist.item", item_id=new_item.id)


@blueprint.post("/playlist/<item_id>/sposta")
def move(item_id: str):
    step = {"su": -1, "giu": 1}.get(request.form.get("direzione", ""))
    if step is None:
        return _rejected({"direzione": "Direzione non valida."})

    def shift(config: Config) -> Config:
        items = list(config.items)
        position = items.index(_item(config, item_id))
        target = position + step
        if 0 <= target < len(items):
            items[position], items[target] = items[target], items[position]
        return replace(config, items=tuple(items))

    services().settings.update(shift)
    return redirect(url_for("playlist.index"), code=303)


def _losses(item: PlaylistItem, info: PluginInfo | None) -> list[str]:
    """Ciò che si perde togliendo l'elemento, detto con le etichette dei campi."""
    losses = []
    for field in info.fields if info else ():
        value = item.settings.get(field.key)
        if field.type == "list" and isinstance(value, list) and value:
            losses.append(f"{field.label}: {len(value)} {'voce' if len(value) == 1 else 'voci'}")
        elif field.type == "secret" and isinstance(value, str) and value:
            losses.append(f"{field.label} (salvato e non visibile: andrà reinserito)")
        elif field.type == "text" and isinstance(value, str) and value.strip():
            losses.append(f"{field.label}: il testo scritto")
    return losses


@blueprint.get("/playlist/<item_id>/elimina")
def confirm_remove(item_id: str):
    app_services = services()
    current = _item(app_services.settings.load(), item_id)
    info = app_services.registry.available().get(current.plugin)
    return render_template("elemento_elimina.html", item=current, info=info, detail=_detail(current, info),
                           losses=_losses(current, info))


@blueprint.post("/playlist/<item_id>/elimina")
def remove(item_id: str):
    def drop(config: Config) -> Config:
        _item(config, item_id)
        return replace(config, items=tuple(item for item in config.items if item.id != item_id))

    services().settings.update(drop)
    return _done("Elemento tolto dalla playlist.")


@blueprint.route("/playlist/<item_id>", methods=["GET", "POST"])
def item(item_id: str):
    app_services = services()
    current = _item(app_services.settings.load(), item_id)
    info = app_services.registry.available().get(current.plugin)
    if request.method != "POST":  # anche HEAD: solo POST passa dal controllo CSRF
        return render_template("elemento.html", item=current, info=info, item_fields=ITEM_FIELDS,
                               prefix=PLUGIN_PREFIX, preview=read_status(app_services.config.data_dir, item_id),
                               lists=list_sections(app_services.registry, current, info) if info else [])
    if info is None:
        return _rejected({"plugin": "Il modulo di questo elemento non è installato."}, "playlist.item",
                         item_id=item_id)

    common, errors = read_fields(ITEM_FIELDS, request.form)
    settings, setting_errors = read_fields(info.fields, request.form, PLUGIN_PREFIX)
    errors.update(setting_errors)
    list_keys = [field.key for field in info.fields if field.type == "list"]
    secret_keys = [field.key for field in info.fields if field.type == "secret"]

    def with_lists(old: PlaylistItem) -> dict:
        """Questo modulo non contiene gli elenchi: restano quelli salvati. Così i valori riservati lasciati vuoti."""
        kept = {key: old.settings[key] for key in list_keys if key in old.settings}
        kept.update({key: old.settings[key] for key in secret_keys if key not in settings and key in old.settings})
        return {**settings, **kept}

    if not errors:
        plugin, today = app_services.registry.create(info.id), app_services.now().date()
        try:
            complete = validate_settings(info.fields, with_lists(current))
        except SettingsError as error:
            errors["settings"] = str(error)
        else:
            errors.update({f"check{n}": text for n, text in enumerate(plugin.check(complete, today))})
            if not errors and plugin.expired(complete, today):
                # Salvandolo sparirebbe dalla playlist entro pochi minuti: di solito è una data scritta male.
                errors["expired"] = "La data è già passata: scegline una da oggi in poi."
    if errors:
        return _rejected(errors, "playlist.item", item_id=item_id)

    def save(config: Config) -> Config:
        old = _item(config, item_id)
        updated = replace(old, settings=with_lists(old), **common)
        return replace(config, items=tuple(updated if entry.id == item_id else entry for entry in config.items))

    app_services.settings.update(save)
    request_preview(app_services.config.data_dir, item_id)
    return _done("Impostazioni salvate. L'anteprima si aggiorna tra pochi secondi.", "playlist.item", item_id=item_id)


def _preview_json(item_id: str, status: PreviewStatus) -> dict:
    return {
        "made_at": status.made_at.isoformat() if status.made_at else None,
        "error": status.error,
        "pending": status.pending,
        "image": url_for("playlist.preview_image", item_id=item_id,
                         v=int(status.made_at.timestamp())) if status.has_image and status.made_at else None,
    }


@blueprint.get("/playlist/<item_id>/anteprima.png")
def preview_image(item_id: str):
    app_services = services()
    _item(app_services.settings.load(), item_id)  # solo elementi esistenti: l'id diventa un nome di file
    path = image_path(app_services.config.data_dir, item_id)
    if not path.is_file():
        raise NotFound()
    response = send_file(path, mimetype="image/png", max_age=0)
    response.headers["Cache-Control"] = "private, no-cache"
    return response


@blueprint.get("/playlist/<item_id>/anteprima.json")
def preview_state(item_id: str):
    app_services = services()
    _item(app_services.settings.load(), item_id)
    return jsonify(_preview_json(item_id, read_status(app_services.config.data_dir, item_id)))


@blueprint.post("/playlist/<item_id>/anteprima")
def preview_request(item_id: str):
    app_services = services()
    _item(app_services.settings.load(), item_id)
    status = read_status(app_services.config.data_dir, item_id)
    now = app_services.now()
    if status.pending:
        message, ok = "Anteprima già richiesta: arriva tra pochi secondi.", True
    elif status.made_at is not None and timedelta(0) <= now - status.made_at < PREVIEW_PAUSE:
        message, ok = "Anteprima appena fatta: riprova tra qualche secondo.", False
    else:
        request_preview(app_services.config.data_dir, item_id)
        message, ok = "Sto preparando l'anteprima: pochi secondi.", True
    if wants_json():
        return jsonify(ok=ok, message=message, **_preview_json(item_id, read_status(app_services.config.data_dir,
                                                                                    item_id))), 200 if ok else 409
    flash(message, "ok" if ok else "errore")
    return redirect(url_for("playlist.item", item_id=item_id), code=303)
