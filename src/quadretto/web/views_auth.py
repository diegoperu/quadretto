"""Accesso e uscita."""

from __future__ import annotations

import logging

from flask import Blueprint, g, redirect, render_template, request, session, url_for

from .app import clear_session_cookie, set_session_cookie
from .services import services

blueprint = Blueprint("auth", __name__)
log = logging.getLogger(__name__)


def client_address() -> str:
    # Dietro nginx, waitress mette qui l'indirizzo reale (solo dal proxy fidato 127.0.0.1).
    return request.remote_addr or "?"


def wait_message(seconds: int) -> str:
    minutes = (seconds + 59) // 60
    return f"Troppi tentativi sbagliati. Riprova tra {minutes} minut{'o' if minutes == 1 else 'i'}."


def start_session(response):
    """Nuovo token a ogni accesso; il vecchio, se c'era, smette di valere. Anche il token dei moduli cambia."""
    app_services = services()
    app_services.sessions.revoke(g.get("session_token"))
    session.clear()
    token = app_services.sessions.create()
    g.session_token = None
    set_session_cookie(response, token)
    return response


@blueprint.route("/accesso", methods=["GET", "POST"])
def login():
    app_services = services()
    if g.get("session_token"):
        return redirect(url_for("now.index"))
    if not app_services.passwords.is_set():
        return render_template("accesso.html", unavailable=True), 503
    if request.method != "POST":  # anche HEAD: solo POST passa dal controllo CSRF e conta come tentativo
        return render_template("accesso.html")

    address = client_address()
    wait = app_services.throttle.retry_after(address)
    if wait:
        response = render_template("accesso.html", error=wait_message(wait)), 429, {"Retry-After": str(wait)}
        return response
    if not app_services.passwords.verify(request.form.get("password", "")):
        app_services.throttle.failure(address)
        log.warning("accesso rifiutato (indirizzo %s)", address)
        return render_template("accesso.html", error="Password sbagliata."), 401
    app_services.throttle.success(address)
    log.info("accesso riuscito (indirizzo %s)", address)
    return start_session(redirect(url_for("now.index"), code=303))


@blueprint.route("/esci", methods=["POST"])
def logout():
    services().sessions.revoke(g.get("session_token"))
    g.session_token = None
    session.clear()
    response = redirect(url_for("auth.login"), code=303)
    clear_session_cookie(response)
    return response
