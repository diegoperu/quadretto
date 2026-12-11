"""Pagina "Ora": cosa c'è sul quadretto, quando cambia, "aggiorna ora"."""

from __future__ import annotations

from flask import Blueprint, flash, jsonify, redirect, render_template, send_file, url_for
from werkzeug.exceptions import NotFound

from .app import wants_json
from .services import services
from .status import PREVIEW_FILE, build_status, request_refresh

blueprint = Blueprint("now", __name__)


def _status():
    app_services = services()
    return build_status(
        app_services.settings.load(), app_services.state(), app_services.config.data_dir,
        app_services.registry, app_services.now(),
    )


@blueprint.get("/")
def index():
    app_services = services()
    return render_template("ora.html", status=_status(), now=app_services.now(),
                           plugins_by_id=app_services.registry.available())


@blueprint.get("/ora.png")
def preview():
    path = services().config.data_dir / PREVIEW_FILE
    if not path.is_file():
        raise NotFound()
    response = send_file(path, mimetype="image/png", max_age=0)
    response.headers["Cache-Control"] = "private, no-cache"
    return response


def _moment(value):
    return value.isoformat() if value else None


@blueprint.get("/stato.json")
def status_json():
    status = _status()
    return jsonify(
        current=status.current.item.id if status.current else None,
        shown_at=_moment(status.shown_at),
        next_change=_moment(status.next_change),
        refreshed_at=_moment(status.refreshed_at),
        paused=status.paused,
        request_pending=status.request_pending,
        refresh_available_at=_moment(status.refresh_available_at),
        has_error=status.last_error is not None,
    )


@blueprint.post("/aggiorna")
def refresh():
    status = _status()
    now = services().now()
    if status.request_pending:
        message, ok = "Aggiornamento già richiesto: il quadretto ci sta lavorando.", True
    elif status.refresh_available_at is not None:
        seconds = int((status.refresh_available_at - now).total_seconds()) + 1
        message, ok = f"Il pannello ha appena cambiato immagine: riprova tra {seconds} secondi.", False
    else:
        request_refresh(services().config.data_dir, now)
        message, ok = "Richiesta inviata: il quadretto cambia immagine in circa un minuto.", True
    if wants_json():
        return jsonify(ok=ok, message=message), 200 if ok else 409
    flash(message, "ok" if ok else "errore")
    return redirect(url_for("now.index"), code=303)
