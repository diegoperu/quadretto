"""L'indirizzo segreto del calendario: controlli prima di usarlo e scaricamento.

L'indirizzo lo scrive l'utente ed è un segreto (chi lo conosce legge tutto il calendario). Per non permettere richieste
verso host a scelta (SSRF) si accetta solo HTTPS verso i servizi elencati qui. Nessun messaggio d'errore e nessun log
contiene l'indirizzo o parti di esso.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from quadretto.core import net

# Host dei servizi (D49 = B). Google: indirizzo segreto in formato iCal; Outlook/Microsoft 365: calendario pubblicato;
# iCloud: calendario condiviso pubblicamente, su un server `pNN-caldav` che cambia da un account all'altro.
FIXED_HOSTS = frozenset({"calendar.google.com", "outlook.office365.com", "outlook.live.com"})
ICLOUD_HOST = re.compile(r"p[0-9]{1,3}-caldav\.icloud\.com")
MAX_ADDRESS_LENGTH = 500
MAX_FILE_BYTES = 4 * 1024 * 1024
FETCH_TIMEOUT = 30.0
_CONTENT_TYPES = ("text/calendar", "text/plain", "application/octet-stream")
_SCHEMES = {"https": "https", "webcal": "https", "webcals": "https"}
# Solo caratteri ASCII visibili: niente spazi, a capo o altro che possa alterare la richiesta.
_PRINTABLE = re.compile(r"[\x21-\x7e]+")


class AddressError(ValueError):
    """Indirizzo non accettabile. Il messaggio non contiene mai l'indirizzo."""


@dataclass(frozen=True)
class CalendarAddress:
    host: str
    path: str
    query: str


def _allowed_host(host: str) -> bool:
    return host in FIXED_HOSTS or ICLOUD_HOST.fullmatch(host) is not None


def parse_address(text: str) -> CalendarAddress:
    address = text.strip()
    if not address or len(address) > MAX_ADDRESS_LENGTH or not _PRINTABLE.fullmatch(address):
        raise AddressError("L'indirizzo del calendario non è valido.")
    try:
        parts = urlsplit(address)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise AddressError("L'indirizzo del calendario non è valido.") from None
    if parts.scheme.lower() not in _SCHEMES:
        raise AddressError("L'indirizzo deve cominciare con https:// o webcal://.")
    if parts.username is not None or parts.password is not None or port is not None or parts.fragment:
        raise AddressError("L'indirizzo del calendario non è valido.")
    if host is None or not _allowed_host(host) or parts.netloc.lower() != host:
        raise AddressError("Sono ammessi i calendari di Google, iCloud e Outlook.")
    if len(parts.path) < 2:
        raise AddressError("L'indirizzo del calendario non è completo.")
    return CalendarAddress(host, parts.path, parts.query)


def fetch_calendar(address: CalendarAddress) -> bytes:
    """Scarica il file iCal. `NetworkError` (con un messaggio generico) se non è raggiungibile o è troppo grande."""
    return net.fetch_bytes(
        address.host, address.path, address.query, "text/calendar", _CONTENT_TYPES,
        timeout=FETCH_TIMEOUT, max_bytes=MAX_FILE_BYTES, secret_path=True,
    )
