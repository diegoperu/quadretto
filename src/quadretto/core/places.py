"""Ricerca di una località per nome (Open-Meteo), per i plugin che dipendono da dove si trova il quadretto.

La città si cerca una volta sola e si ricorda nella memoria dell'elemento; la memoria ripassa dagli stessi controlli
dei dati arrivati dalla rete.
"""

from __future__ import annotations

import logging
import math
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .errors import PluginError, QuadrettoError
from .net import fetch_json

GEOCODING_HOST = "geocoding-api.open-meteo.com"
MAX_RESULTS = 10
MAX_NAME_LENGTH = 100
MIN_QUERY_LENGTH = 2
MAX_QUERY_LENGTH = 60
# Valori del campo "Dove cercare" dei manifest -> codice paese per la ricerca.
COUNTRIES = {"IT": "IT", "ALL": None}

# Fetch(host, path, parametri) -> JSON già decodificato. Sostituibile nei test.
Fetch = Callable[[str, str, Mapping[str, Any]], Any]

log = logging.getLogger(__name__)


class InvalidData(PluginError):
    """Dati del servizio fuori dal formato atteso."""


@dataclass(frozen=True)
class Place:
    name: str
    region: str
    country: str
    latitude: float
    longitude: float

    def raw(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "admin1": self.region,
            "country": self.country,
            "latitude": self.latitude,
            "longitude": self.longitude,
        }


def _coordinate(value: Any, limit: float) -> float:
    # type() e non isinstance(): True e False non sono numeri.
    if type(value) not in (int, float) or not math.isfinite(value) or not -limit <= value <= limit:
        raise InvalidData("località con coordinate non valide")
    return float(value)


def _text(value: Any, required: bool) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str) or not 0 < len(value) <= MAX_NAME_LENGTH:
        raise InvalidData("località con nome non valido")
    if any(unicodedata.category(char).startswith("C") for char in value):
        raise InvalidData("località con nome non valido")
    return value


def parse_place(entry: Any) -> Place:
    if not isinstance(entry, Mapping):
        raise InvalidData("località non valida")
    return Place(
        name=_text(entry.get("name"), required=True),
        region=_text(entry.get("admin1"), required=False),
        country=_text(entry.get("country"), required=False),
        latitude=_coordinate(entry.get("latitude"), 90),
        longitude=_coordinate(entry.get("longitude"), 180),
    )


def _matches(entry: Mapping[str, Any], hint: str) -> bool:
    names = (entry.get(key) for key in ("admin1", "admin2", "admin3", "admin4", "country"))
    return any(isinstance(name, str) and hint in name.casefold() for name in names)


def choose_place(data: Any, hint: str) -> Place:
    """Prima località trovata (Open-Meteo le ordina per rilevanza); con `hint` la prima la cui zona lo contiene."""
    results = data.get("results", []) if isinstance(data, Mapping) else None
    if not isinstance(results, list) or len(results) > MAX_RESULTS:
        raise InvalidData("risposta della ricerca non valida")
    hint = hint.casefold()
    for entry in results:
        if isinstance(entry, Mapping) and (not hint or _matches(entry, hint)):
            return parse_place(entry)
    raise PluginError("città non trovata: controlla il nome nelle impostazioni")


def find_place(name: str, hint: str, country_code: str | None, fetch: Fetch = fetch_json) -> Place:
    params: dict[str, Any] = {"name": name, "count": MAX_RESULTS, "language": "it", "format": "json"}
    if country_code:
        params["countryCode"] = country_code
    return choose_place(fetch(GEOCODING_HOST, "/v1/search", params), hint)


def parse_query(text: str) -> tuple[str, str]:
    """"Città" oppure "Città, zona": la zona (provincia, regione o paese) sceglie tra località omonime."""
    name, _, hint = text.partition(",")
    name, hint = name.strip(), hint.strip()
    if not MIN_QUERY_LENGTH <= len(name) <= MAX_QUERY_LENGTH:
        raise PluginError("scrivi il nome della città nelle impostazioni")
    return name, hint


def remembered_place(
    memory: dict[str, Any],
    city: str,
    country: str,
    find: Callable[[str, str, str | None], Place],
    unavailable: str,
) -> Place:
    """La località delle impostazioni: dalla memoria se la richiesta è la stessa, altrimenti cercata con `find`.

    Cambiando località la memoria si svuota: ciò che era stato salvato per quella di prima non vale più.
    `unavailable` è il messaggio da mostrare se la rete o il servizio non rispondono.
    """
    name, hint = parse_query(city)
    query = [name, hint, country]
    if memory.get("query") == query:
        try:
            return parse_place(memory.get("place"))
        except QuadrettoError:
            log.warning("località salvata non valida: la cerco di nuovo")
    try:
        place = find(name, hint, COUNTRIES[country])
    except PluginError:
        raise
    except QuadrettoError as error:
        raise PluginError(unavailable) from error
    memory.clear()
    memory["query"] = query
    memory["place"] = place.raw()
    return place
