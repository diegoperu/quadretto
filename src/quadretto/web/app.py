"""Applicazione Flask: sicurezza comune a tutte le pagine (accesso, CSRF, header, Host, errori)."""

from __future__ import annotations

import ipaddress
import logging
from pathlib import Path

from flask import Flask, g, jsonify, redirect, render_template, request, send_from_directory, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.exceptions import HTTPException
from werkzeug.wrappers import Response

from .auth import load_or_create_secret
from .config import WebConfig
from .services import EXTENSION_KEY, build_services, services

# Una foto (25 MB) più il resto del modulo. nginx applica lo stesso limite prima di passare la richiesta.
MAX_REQUEST_BYTES = 25 * 1024 * 1024 + 256 * 1024
# Campi di testo dei moduli (i file vanno su disco). Deve restare ben sopra 64 KiB: Werkzeug conta nel limite anche il
# blocco di 64 KiB che sta leggendo, file compresi, più la coda rimasta dal precedente.
MAX_FORM_MEMORY_BYTES = 256 * 1024
SESSION_COOKIE_MAX_AGE = 30 * 24 * 3600
PUBLIC_ENDPOINTS = {"auth.login", "static", "font"}
FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"
FONT_FILE = "Nunito-Variable.ttf"

CONTENT_SECURITY_POLICY = "; ".join((
    "default-src 'none'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self'",
    "font-src 'self'",
    "connect-src 'self'",
    "form-action 'self'",
    "base-uri 'none'",
    "frame-ancestors 'none'",
))
SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    # same-origin e non no-referrer: su HTTPS Flask-WTF rifiuta i moduli senza Referer della stessa origine.
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}

log = logging.getLogger(__name__)
csrf = CSRFProtect()


def session_cookie_name(config: WebConfig) -> str:
    # Il prefisso __Host- obbliga il browser a Secure, Path=/ e nessun dominio.
    return "__Host-quadretto" if config.secure_cookies else "quadretto"


def wants_json() -> bool:
    return request.accept_mimetypes.best == "application/json"


def _host_allowed(config: WebConfig) -> bool:
    host = request.host.lower()
    host = host[1:host.find("]")] if host.startswith("[") else host.split(":", 1)[0]
    if host in config.host_names:
        return True
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _check_request() -> Response | None:
    app_services = services()
    if not _host_allowed(app_services.config):
        # Un nome estraneo nell'Host è il segno di un attacco di DNS rebinding da una pagina esterna.
        log.warning("richiesta rifiutata: nome host non previsto")
        return Response("Richiesta non valida", status=400, mimetype="text/plain")
    token = request.cookies.get(session_cookie_name(app_services.config))
    valid, renewed = app_services.sessions.check(token)
    g.session_token = token if valid else None
    g.session_renewed = renewed
    if valid or request.endpoint in PUBLIC_ENDPOINTS:
        return None
    if wants_json() or request.method not in ("GET", "HEAD"):
        return jsonify(error="accesso richiesto", message="Accesso scaduto: ricarica la pagina ed entra di nuovo."), 401
    return redirect(url_for("auth.login"))


def set_session_cookie(response: Response, token: str) -> None:
    config = services().config
    response.set_cookie(
        session_cookie_name(config), token, max_age=SESSION_COOKIE_MAX_AGE, path="/",
        secure=config.secure_cookies, httponly=True, samesite="Strict",
    )


def clear_session_cookie(response: Response) -> None:
    config = services().config
    response.delete_cookie(
        session_cookie_name(config), path="/", secure=config.secure_cookies, httponly=True, samesite="Strict",
    )


def _finish(response: Response) -> Response:
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    response.headers.setdefault("Cache-Control", "no-store")
    token = g.get("session_token")
    if token and g.get("session_renewed"):
        set_session_cookie(response, token)
    return response


def _error_page(status: int, message: str):
    if wants_json():
        # Lo script delle pagine legge "message".
        return jsonify(error=message, message=message), status
    return render_template("errore.html", status=status, message=message), status


def _register_errors(app: Flask) -> None:
    messages = {
        400: "Richiesta non valida.",
        404: "Pagina non trovata.",
        405: "Operazione non consentita.",
        413: "File troppo grande: al massimo 25 MB per foto.",
    }

    @app.errorhandler(CSRFError)
    def csrf_error(error: CSRFError):
        log.warning("modulo rifiutato: controllo CSRF non superato")
        return _error_page(400, "Il modulo è scaduto: ricarica la pagina e riprova.")

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException):
        status = error.code or 500
        if status == 413:
            log.warning("richiesta rifiutata: troppo grande (%s byte)", request.content_length)
        return _error_page(status, messages.get(status, "Qualcosa non ha funzionato."))

    @app.errorhandler(Exception)
    def unexpected(error: Exception):
        log.exception("errore inatteso nell'interfaccia web")
        return _error_page(500, "Qualcosa non ha funzionato. Riprova tra poco.")


def create_app(config: WebConfig, **service_overrides) -> Flask:
    app = Flask(__name__)
    config.web_dir.mkdir(parents=True, exist_ok=True)
    app.config.update(
        SECRET_KEY=load_or_create_secret(config.web_dir / "secret_key"),
        MAX_CONTENT_LENGTH=MAX_REQUEST_BYTES,
        MAX_FORM_PARTS=64,
        MAX_FORM_MEMORY_SIZE=MAX_FORM_MEMORY_BYTES,
        # Il cookie di Flask serve solo al token CSRF e ai messaggi tra una pagina e l'altra.
        SESSION_COOKIE_NAME="__Host-moduli" if config.secure_cookies else "moduli",
        SESSION_COOKIE_SECURE=config.secure_cookies,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_PATH="/",
        # La pagina può restare aperta a lungo sul telefono: il token vale finché vale il cookie dei moduli.
        WTF_CSRF_TIME_LIMIT=None,
        TEMPLATES_AUTO_RELOAD=False,
    )
    app.extensions[EXTENSION_KEY] = build_services(config, **service_overrides)
    # Prima l'accesso, poi il CSRF: il controllo CSRF legge il corpo (fino a 25 MB), da non fare per chi non è entrato.
    app.before_request(_check_request)
    csrf.init_app(app)
    app.after_request(_finish)
    _register_errors(app)

    @app.get("/nunito.ttf", endpoint="font")
    def font():
        # Il font del pannello, servito dal Pi (niente CDN). Pubblico: serve anche alla pagina di accesso.
        response = send_from_directory(FONT_DIR, FONT_FILE, mimetype="font/ttf", max_age=86400)
        response.headers["Cache-Control"] = "public, max-age=86400"
        return response

    from . import views_auth, views_lists, views_now, views_photos, views_playlist, views_system
    for module in (views_auth, views_lists, views_now, views_photos, views_playlist, views_system):
        app.register_blueprint(module.blueprint)
    from .templating import register_filters
    register_filters(app)
    return app

