"""Pagina "Foto": elenco, caricamento, eliminazione."""

from __future__ import annotations

import logging

from flask import Blueprint, flash, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.exceptions import NotFound

from ..core.errors import QuadrettoError
from ..plugins.photos.errors import PhotoNotFound
from .app import wants_json
from .services import services
from .status import refresh_refusal, request_refresh
from .views_now import current_status

blueprint = Blueprint("photos", __name__)
log = logging.getLogger(__name__)

MAX_FILES_PER_REQUEST = 20
PHOTO_PLUGIN = "photos"


def _frame(photo_id: str):
    try:
        return services().photos.frame_path(photo_id)
    except PhotoNotFound:
        raise NotFound() from None


@blueprint.get("/foto")
def index():
    app_services = services()
    ids = app_services.photos.ids()
    app_services.thumbnails.prune(set(ids))
    config = app_services.settings.load()
    photo_items = [item for item in config.items if item.plugin == PHOTO_PLUGIN]
    # Le più recenti in alto: chi carica vuole ritrovare subito le foto appena aggiunte.
    info = app_services.registry.available().get(PHOTO_PLUGIN)
    order_field = next((field for field in info.fields if field.key == "order"), None) if info else None
    rows = [
        (item, order_field.label_for(item.settings.get("order", order_field.default)).lower() if order_field else None)
        for item in photo_items
    ]
    return render_template("foto.html", ids=list(reversed(ids)), photo_rows=rows,
                           photo_name=info.name if info else "Foto", fresh=_fresh_photo(ids, photo_items))


def _fresh_photo(ids: list[str], photo_items) -> dict | None:
    """La foto appena caricata (`?nuova=`), con ciò che serve per offrire «Mostrala adesso»."""
    photo_id = request.args.get("nuova", "")
    if photo_id not in ids:
        return None
    target = next((item for item in photo_items if item.enabled), None)
    status, refusal, available_at = current_status(), None, None
    if target is not None:
        refusal = refresh_refusal(status, services().now())
        # Dopo i 180 s il pulsante si riattiva da solo (script); con una richiesta in corso no.
        available_at = status.refresh_available_at if refusal and not status.request_pending else None
    return {"id": photo_id, "target": target, "refusal": refusal, "available_at": available_at}


@blueprint.get("/foto/<photo_id>.jpg")
def full(photo_id: str):
    response = send_file(_frame(photo_id), mimetype="image/jpeg", max_age=0)
    # Gli identificativi non vengono mai riusati: il contenuto di un indirizzo non cambia.
    response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    return response


@blueprint.get("/foto/<photo_id>/miniatura.jpg")
def thumbnail(photo_id: str):
    frame = _frame(photo_id)
    response = send_file(services().thumbnails.path_for(photo_id, frame), mimetype="image/jpeg", max_age=0)
    response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    return response


@blueprint.post("/foto")
def upload():
    files = [file for file in request.files.getlist("foto") if file.filename or file.content_length]
    if not files:
        return _answer(False, "Nessuna foto scelta.", [])
    if len(files) > MAX_FILES_PER_REQUEST:
        return _answer(False, f"Al massimo {MAX_FILES_PER_REQUEST} foto per volta.", [])
    added, problems = [], []
    for position, file in enumerate(files, start=1):
        try:
            added.append(services().photos.add(file.stream))
        except QuadrettoError as error:
            problems.append(f"Foto {position}: {error}")
        except Exception:
            log.exception("caricamento di una foto fallito")
            problems.append(f"Foto {position}: non è stato possibile elaborarla.")
    if added:
        log.info("caricate %d foto", len(added))
    summary = f"{len(added)} foto aggiunte." if added else "Nessuna foto aggiunta."
    return _answer(not problems, " ".join([summary, *problems]), added)


def _answer(ok: bool, message: str, added: list[str]):
    if wants_json():
        return jsonify(ok=ok, message=message, added=added), 200 if ok else 422
    flash(message, "ok" if ok else "errore")
    # L'ultima foto aggiunta, per offrire subito di mostrarla.
    return redirect(url_for("photos.index", nuova=added[-1]) if added else url_for("photos.index"), code=303)


@blueprint.post("/foto/<photo_id>/mostra")
def show_now(photo_id: str):
    """Chiede al renderer di mostrare subito questa foto con il primo elemento «Foto» attivo della playlist."""
    _frame(photo_id)
    app_services = services()
    target = next((item for item in app_services.settings.load().items
                   if item.plugin == PHOTO_PLUGIN and item.enabled), None)
    now = app_services.now()
    if target is None:
        flash("Per mostrarla, aggiungi «Foto» alla playlist o riaccendila.", "errore")
        return redirect(url_for("photos.index"), code=303)
    refusal = refresh_refusal(current_status(), now)
    if refusal:
        flash(refusal, "errore")
        return redirect(url_for("photos.index", nuova=photo_id), code=303)
    request_refresh(app_services.config.data_dir, now, target.id, photo_id)
    log.info("richiesta di mostrare una foto")
    flash("Richiesta inviata: la foto arriva sul quadretto in circa un minuto.", "ok")
    return redirect(url_for("now.index"), code=303)


@blueprint.get("/foto/<photo_id>/elimina")
def confirm_remove(photo_id: str):
    _frame(photo_id)
    return render_template("foto_elimina.html", photo_id=photo_id)


@blueprint.post("/foto/<photo_id>/elimina")
def remove(photo_id: str):
    _frame(photo_id)
    app_services = services()
    app_services.photos.remove(photo_id)
    app_services.thumbnails.discard(photo_id)
    log.info("foto eliminata")
    if wants_json():
        return jsonify(ok=True)
    flash("Foto eliminata.", "ok")
    return redirect(url_for("photos.index"), code=303)
