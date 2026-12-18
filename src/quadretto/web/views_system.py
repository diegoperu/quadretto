"""Pagina "Sistema": stato del dispositivo, regolazioni del pannello, impronta del certificato, password, sessioni,
tema."""

from __future__ import annotations

import logging
from dataclasses import replace

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from ..core.config import DISPLAY_FIELDS, DisplaySettings
from .app import clear_session_cookie
from .auth import PasswordError, check_new_password
from .forms import read_fields
from .services import services
from .system_info import collect
from .views_auth import client_address, start_session, wait_message

blueprint = Blueprint("system", __name__)
log = logging.getLogger(__name__)

THEMES = ("auto", "chiaro", "scuro")
THEME_COOKIE = "tema"
THEME_MAX_AGE = 365 * 24 * 3600


def current_theme() -> str:
    value = request.cookies.get(THEME_COOKIE, "auto")
    return value if value in THEMES else "auto"


@blueprint.get("/sistema")
def index():
    app_services = services()
    return render_template(
        "sistema.html",
        info=collect(app_services.config.data_dir, app_services.config.tls_cert),
        state=app_services.state(),
        photo_count=len(app_services.photos.ids()),
        session_count=app_services.sessions.count(),
        themes=THEMES,
        config=app_services.settings.load(),
        display_fields=DISPLAY_FIELDS,
    )


def _back(message: str, category: str):
    flash(message, category)
    return redirect(url_for("system.index"), code=303)


@blueprint.post("/sistema/pannello")
def panel():
    values, errors = read_fields(DISPLAY_FIELDS, request.form)
    if errors:
        for message in errors.values():
            flash(message, "errore")
        return redirect(url_for("system.index"), code=303)
    services().settings.update(lambda config: replace(config, display=DisplaySettings(**values)))
    return _back("Regolazioni del pannello salvate. Si vedranno al prossimo cambio di immagine.", "ok")


@blueprint.post("/sistema/password")
def change_password():
    app_services = services()
    address = client_address()
    wait = app_services.throttle.retry_after(address)
    if wait:
        return _back(wait_message(wait), "errore")
    if not app_services.passwords.verify(request.form.get("attuale", "")):
        app_services.throttle.failure(address)
        log.warning("cambio password: password attuale sbagliata (indirizzo %s)", address)
        return _back("La password attuale è sbagliata.", "errore")
    app_services.throttle.success(address)
    new, repeated = request.form.get("nuova", ""), request.form.get("ripeti", "")
    if new != repeated:
        return _back("Le due password nuove non coincidono.", "errore")
    try:
        check_new_password(new)
    except PasswordError as error:
        return _back(f"{str(error).capitalize()}.", "errore")
    app_services.passwords.set(new)
    # Una password nuova chiude tutte le altre sessioni: chi la conosceva prima non resta dentro.
    app_services.sessions.revoke_all()
    log.info("password cambiata dal web; sessioni chiuse")
    g.session_token = None
    response = start_session(redirect(url_for("system.index"), code=303))
    # Dopo start_session, che azzera il cookie dei moduli (e con esso i messaggi).
    flash("Password cambiata. Gli altri dispositivi dovranno rifare l'accesso.", "ok")
    return response


@blueprint.post("/sistema/esci-ovunque")
def logout_everywhere():
    app_services = services()
    app_services.sessions.revoke_all()
    g.session_token = None
    log.info("chiuse tutte le sessioni")
    response = redirect(url_for("auth.login"), code=303)
    clear_session_cookie(response)
    return response


@blueprint.post("/sistema/tema")
def theme():
    value = request.form.get("tema", "")
    if value not in THEMES:
        return _back("Tema non valido.", "errore")
    response = redirect(url_for("system.index"), code=303)
    response.set_cookie(
        THEME_COOKIE, value, max_age=THEME_MAX_AGE, path="/",
        secure=services().config.secure_cookies, httponly=True, samesite="Strict",
    )
    return response
