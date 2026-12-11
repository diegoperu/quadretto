"""Riga di comando del servizio web.

    python -m quadretto.web serve              servizio (sul Pi: dietro nginx, su 127.0.0.1:8081)
    python -m quadretto.web serve --dev        sviluppo sul PC: HTTP su 127.0.0.1, cookie senza Secure
    python -m quadretto.web set-password       imposta la password (chiesta due volte, mai sulla riga di comando)
"""

from __future__ import annotations

import argparse
import getpass
import ipaddress
import logging
import sys
from pathlib import Path

from ..core.paths import default_data_dir
from .auth import PasswordError, PasswordStore, SessionStore
from .config import DEFAULT_TLS_CERT, WebConfig, default_host_names, default_web_dir

DEFAULT_LISTEN = "127.0.0.1:8081"
PROXY = "127.0.0.1"

log = logging.getLogger("quadretto.web")


def _loopback(listen: str) -> bool:
    host = listen.rsplit(":", 1)[0].strip("[]")
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _serve(args: argparse.Namespace) -> int:
    import waitress

    from .app import MAX_REQUEST_BYTES, create_app

    if not _loopback(args.listen):
        # Fuori da 127.0.0.1 non c'è HTTPS: solo nginx deve poter raggiungere il servizio.
        log.error("il servizio ascolta solo su un indirizzo locale (127.0.0.1 o ::1)")
        return 2
    config = WebConfig(
        data_dir=args.data_dir,
        web_dir=args.web_dir,
        secure_cookies=not args.dev,
        host_names=tuple(dict.fromkeys((*default_host_names(), *args.host))),
        tls_cert=None if args.dev else args.tls_cert,
    )
    app = create_app(config)
    options = dict(
        listen=args.listen,
        threads=4,
        connection_limit=32,
        channel_timeout=60,
        max_request_body_size=MAX_REQUEST_BYTES,
        ident="quadretto",
    )
    if not args.dev:
        options.update(
            trusted_proxy=PROXY,
            trusted_proxy_count=1,
            trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"},
            clear_untrusted_proxy_headers=True,
        )
    waitress.serve(app, **options)
    return 0


def _set_password(args: argparse.Namespace) -> int:
    if not sys.stdin.isatty():
        log.error("la password va scritta da un terminale")
        return 2
    first = getpass.getpass("Nuova password: ")
    if getpass.getpass("Ripeti la password: ") != first:
        log.error("le due password non coincidono")
        return 1
    try:
        PasswordStore(args.web_dir / "password").set(first)
    except PasswordError as error:
        log.error("%s", error)
        return 1
    # Chi conosceva la password precedente non deve restare dentro.
    SessionStore(args.web_dir / "sessions.json").revoke_all()
    print("Password impostata; tutti i dispositivi dovranno rifare l'accesso.")
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="quadretto.web", description="Interfaccia web del quadretto")
    parser.add_argument("--data-dir", type=Path, default=default_data_dir())
    parser.add_argument("--web-dir", type=Path, default=default_web_dir())
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="avvia il servizio")
    serve.add_argument("--listen", default=DEFAULT_LISTEN)
    serve.add_argument("--dev", action="store_true", help="sviluppo: HTTP locale, cookie senza Secure")
    serve.add_argument("--host", action="append", default=[], help="nome accettato in più (ripetibile)")
    serve.add_argument("--tls-cert", type=Path, default=Path(DEFAULT_TLS_CERT))
    serve.set_defaults(handler=_serve)

    commands.add_parser("set-password", help="imposta la password").set_defaults(handler=_set_password)
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = _parser().parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
