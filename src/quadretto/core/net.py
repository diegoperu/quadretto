"""Richieste JSON verso servizi esterni, per i plugin che ne hanno bisogno.

Regole: solo HTTPS con certificato verificato, solo verso l'host indicato dal plugin, nessun reindirizzamento, nessun
proxy preso dall'ambiente, tempo massimo e dimensione massima della risposta. Il chiamante valida poi il contenuto.
"""

from __future__ import annotations

import http.client
import json
import logging
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Collection, Mapping
from typing import Any, BinaryIO

from .errors import QuadrettoError

DEFAULT_TIMEOUT = 10.0
DEFAULT_MAX_BYTES = 256 * 1024
_CHUNK = 16 * 1024
_USER_AGENT = "quadretto"

log = logging.getLogger(__name__)


class NetworkError(QuadrettoError):
    """Servizio esterno non raggiungibile o risposta inattesa. Il messaggio è generico: i dettagli vanno nei log."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # Un reindirizzamento potrebbe portare fuori dall'host consentito: si tratta come un errore.
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102 (firma di urllib)
        raise urllib.error.HTTPError(req.full_url, code, "reindirizzamento non consentito", headers, fp)


def build_url(host: str, path: str, params: Mapping[str, str | int | float] | str) -> str:
    """`params` è un dizionario da codificare oppure, per un indirizzo che arriva già scritto, la query così com'è."""
    if not host or "/" in host or "@" in host or ":" in host:
        raise ValueError("host non valido")
    if not path.startswith("/"):
        raise ValueError("percorso non valido")
    query = params if isinstance(params, str) else urllib.parse.urlencode(params)
    return urllib.parse.urlunsplit(("https", host, path, query, ""))


def _opener() -> urllib.request.OpenerDirector:
    context = ssl.create_default_context()  # verifica certificato e nome dell'host
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=context),
        _NoRedirect(),
    )


def read_limited(stream: BinaryIO, max_bytes: int, deadline: float) -> bytes:
    """Legge al massimo `max_bytes` entro l'istante `deadline` (time.monotonic), anche se il server manda a gocce."""
    chunks: list[bytes] = []
    total = 0
    while True:
        if time.monotonic() > deadline:
            raise NetworkError("il servizio risponde troppo lentamente")
        chunk = stream.read(_CHUNK)
        if not chunk:
            return b"".join(chunks)
        total += len(chunk)
        if total > max_bytes:
            raise NetworkError("risposta troppo grande")
        chunks.append(chunk)


def _reject_constant(name: str) -> Any:
    raise ValueError(f"valore non ammesso: {name}")


def parse_json(body: bytes) -> Any:
    try:
        return json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError) as error:
        raise NetworkError("risposta non valida") from error


def fetch_bytes(
    host: str,
    path: str,
    params: Mapping[str, str | int | float] | str,
    accept: str,
    content_types: Collection[str],
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    secret_path: bool = False,
) -> bytes:
    """Scarica una risorsa HTTPS (solo GET, 200, tipo di contenuto ammesso).

    Con `secret_path` il percorso e la query sono riservati (es. l'indirizzo segreto di un calendario): nei log finisce
    solo l'host e il tipo dell'errore, e la causa originale non viene collegata all'errore (potrebbe citare l'indirizzo).
    """
    url = build_url(host, path, params)
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": accept})
    deadline = time.monotonic() + timeout
    where = host if secret_path else f"{host}{path}"
    try:
        with _opener().open(request, timeout=timeout) as response:
            if response.status != 200:
                raise NetworkError("il servizio ha risposto con un errore")
            if response.headers.get_content_type() not in content_types:
                raise NetworkError("risposta non valida")
            return read_limited(response, max_bytes, deadline)
    except NetworkError:
        log.warning("richiesta a %s fallita", where, exc_info=not secret_path)
        raise
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as error:
        if secret_path:
            log.warning("richiesta a %s fallita (%s)", where, type(error).__name__)
            raise NetworkError("servizio non raggiungibile") from None
        log.warning("richiesta a %s fallita: %s", where, error)
        raise NetworkError("servizio non raggiungibile") from error


def fetch_json(
    host: str,
    path: str,
    params: Mapping[str, str | int | float],
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> Any:
    body = fetch_bytes(host, path, params, "application/json", ("application/json",), timeout, max_bytes)
    return parse_json(body)
