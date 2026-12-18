"""Schema delle impostazioni: unica fonte di verità per la validazione (e, in seguito, per i moduli web).

La validazione è a whitelist: tipo esatto, limiti obbligatori, nessuna chiave sconosciuta, nessuna conversione
implicita.
"""

from __future__ import annotations

import datetime as dt
import math
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .errors import SettingsError

KEY_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,31}")
DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
TIME_PATTERN = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
MAX_LABEL_LENGTH = 100
MAX_STRING_LENGTH = 500
MAX_CHOICES = 50
MAX_TEXT_LINES = 10
MAX_LIST_ITEMS = 100
MAX_LIST_FIELDS = 8
# Un elenco contiene righe di campi semplici: niente elenchi annidati né testi lunghi.
_ROW_TYPES = {"string", "int", "float", "bool", "choice", "date", "time"}


@dataclass(frozen=True)
class Field:
    key: str
    type: str
    label: str
    default: Any
    minimum: float | None = None
    maximum: float | None = None
    max_length: int | None = None
    choices: tuple[str, ...] = ()
    # Nomi da mostrare per le scelte (D31), nello stesso ordine di `choices`; vuoto = si mostra il valore.
    choice_labels: tuple[str, ...] = ()
    # Per date e numeri interi: la stringa vuota significa "non indicato".
    optional: bool = False
    # Solo per gli elenchi: i campi di ogni riga e il numero massimo di righe.
    fields: tuple[Field, ...] = ()
    max_items: int | None = None

    def label_for(self, choice: str) -> str:
        if self.choice_labels and choice in self.choices:
            return self.choice_labels[self.choices.index(choice)]
        return choice

    def validate(self, value: Any) -> Any:
        try:
            return _VALIDATORS[self.type](self, value)
        except ValueError as error:
            raise SettingsError(f"{self.label}: {error}") from None


def _string(field: Field, value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("serve un testo")
    if len(value) > field.max_length:
        raise ValueError(f"al massimo {field.max_length} caratteri")
    if any(unicodedata.category(char).startswith("C") for char in value):
        raise ValueError("contiene caratteri non ammessi")
    return value


def _secret(field: Field, value: Any) -> str:
    """Un valore riservato (es. l'indirizzo segreto di un calendario): validato come testo, ma la web non lo rimostra.

    Il messaggio d'errore non contiene mai il valore. Vuoto = non ancora impostato.
    """
    return _string(field, value)


def _text(field: Field, value: Any) -> str:
    """Testo su più righe: solo "\\n" come a capo (mai "\\r"), al massimo MAX_TEXT_LINES righe."""
    if not isinstance(value, str):
        raise ValueError("serve un testo")
    if len(value) > field.max_length:
        raise ValueError(f"al massimo {field.max_length} caratteri")
    if any(char != "\n" and unicodedata.category(char).startswith("C") for char in value):
        raise ValueError("contiene caratteri non ammessi")
    if value.count("\n") >= MAX_TEXT_LINES:
        raise ValueError(f"al massimo {MAX_TEXT_LINES} righe")
    return value


def _in_range(field: Field, number: float) -> float:
    if not field.minimum <= number <= field.maximum:
        raise ValueError(f"deve essere tra {field.minimum:g} e {field.maximum:g}")
    return number


def _integer(field: Field, value: Any) -> int | str:
    if field.optional and value == "":
        return value
    # type() e non isinstance(): True e False non sono numeri accettabili.
    if type(value) is not int:
        raise ValueError("serve un numero intero")
    return _in_range(field, value)


def _decimal(field: Field, value: Any) -> float:
    if type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)):
        raise ValueError("serve un numero")
    return float(_in_range(field, value))


def _boolean(field: Field, value: Any) -> bool:
    if type(value) is not bool:
        raise ValueError("serve vero o falso")
    return value


def _choice(field: Field, value: Any) -> str:
    if not isinstance(value, str) or value not in field.choices:
        raise ValueError(f"valori ammessi: {', '.join(field.choices)}")
    return value


def _date(field: Field, value: Any) -> str:
    if field.optional and value == "":
        return value
    if isinstance(value, str) and DATE_PATTERN.fullmatch(value):
        try:
            dt.date.fromisoformat(value)
            return value
        except ValueError:
            pass  # data inesistente (es. 30 febbraio): stesso messaggio del formato errato
    raise ValueError("serve una data valida nel formato AAAA-MM-GG")


def _time(field: Field, value: Any) -> str:
    if not isinstance(value, str) or not TIME_PATTERN.fullmatch(value):
        raise ValueError("serve un orario nel formato HH:MM")
    return value


def _list(field: Field, value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise ValueError("serve un elenco")
    if len(value) > field.max_items:
        raise ValueError(f"al massimo {field.max_items} voci")
    rows = []
    for number, row in enumerate(value, 1):
        try:
            rows.append(validate_settings(field.fields, row))
        except SettingsError as error:
            raise ValueError(f"voce {number}: {error}") from None
    return rows


_VALIDATORS: dict[str, Callable[[Field, Any], Any]] = {
    "list": _list,
    "string": _string,
    "secret": _secret,
    "text": _text,
    "int": _integer,
    "float": _decimal,
    "bool": _boolean,
    "choice": _choice,
    "date": _date,
    "time": _time,
}

_COMMON_KEYS = {"key", "type", "label", "default"}
# Chiavi facoltative per tipo: i manifest che non le usano continuano a valere.
_OPTIONAL_KEYS = {"choice": {"choice_labels"}, "date": {"optional"}, "int": {"optional"}}
_EXTRA_KEYS = {
    "list": {"fields", "max_items"},
    "string": {"max_length"},
    "secret": {"max_length"},
    "text": {"max_length"},
    "int": {"minimum", "maximum"},
    "float": {"minimum", "maximum"},
    "bool": set(),
    "choice": {"choices"},
    "date": set(),
    "time": set(),
}


def parse_field(raw: Any) -> Field:
    """Costruisce un campo dalla descrizione di un manifest, rifiutando tutto ciò che non è previsto."""
    if not isinstance(raw, Mapping):
        raise SettingsError("campo: serve un oggetto")
    kind = raw.get("type")
    if not isinstance(kind, str) or kind not in _EXTRA_KEYS:
        raise SettingsError("campo: tipo sconosciuto")
    required = _COMMON_KEYS | _EXTRA_KEYS[kind]
    if not required <= set(raw) <= required | _OPTIONAL_KEYS.get(kind, set()):
        raise SettingsError(f"campo di tipo {kind}: chiavi mancanti o in più")

    key, label = raw["key"], raw["label"]
    if not isinstance(key, str) or not KEY_PATTERN.fullmatch(key):
        raise SettingsError("campo: chiave non valida")
    if not isinstance(label, str) or not 0 < len(label) <= MAX_LABEL_LENGTH:
        raise SettingsError(f"campo {key}: etichetta non valida")

    limits: dict[str, Any] = {}
    if "minimum" in raw:
        low, high = raw["minimum"], raw["maximum"]
        if type(low) not in (int, float) or type(high) not in (int, float) or not low <= high:
            raise SettingsError(f"campo {key}: limiti non validi")
        limits = {"minimum": low, "maximum": high}
    if "max_length" in raw:
        length = raw["max_length"]
        if type(length) is not int or not 0 < length <= MAX_STRING_LENGTH:
            raise SettingsError(f"campo {key}: lunghezza massima non valida")
        limits = {"max_length": length}
    if "choices" in raw:
        choices = raw["choices"]
        if (
            not isinstance(choices, list)
            or not 0 < len(choices) <= MAX_CHOICES
            or not all(isinstance(item, str) and item for item in choices)
            or len(set(choices)) != len(choices)
        ):
            raise SettingsError(f"campo {key}: elenco di scelte non valido")
        limits = {"choices": tuple(choices)}
        labels = raw.get("choice_labels", [])
        if labels:
            if (
                not isinstance(labels, list)
                or len(labels) != len(choices)
                or not all(isinstance(item, str) and 0 < len(item) <= MAX_LABEL_LENGTH for item in labels)
                or any(unicodedata.category(char).startswith("C") for item in labels for char in item)
            ):
                raise SettingsError(f"campo {key}: nomi delle scelte non validi")
            limits["choice_labels"] = tuple(labels)

    if "optional" in raw:
        if type(raw["optional"]) is not bool:
            raise SettingsError(f"campo {key}: 'optional' deve essere vero o falso")
        limits["optional"] = raw["optional"]
    if kind == "list":
        limits = _list_limits(key, raw["fields"], raw["max_items"])

    field = Field(key=key, type=kind, label=label, default=raw["default"], **limits)
    field.validate(field.default)
    return field


def _list_limits(key: str, raw_fields: Any, max_items: Any) -> dict[str, Any]:
    if type(max_items) is not int or not 0 < max_items <= MAX_LIST_ITEMS:
        raise SettingsError(f"campo {key}: numero massimo di voci non valido")
    if not isinstance(raw_fields, list) or not 0 < len(raw_fields) <= MAX_LIST_FIELDS:
        raise SettingsError(f"campo {key}: campi delle righe non validi")
    fields = tuple(parse_field(entry) for entry in raw_fields)
    if any(field.type not in _ROW_TYPES for field in fields) or len({f.key for f in fields}) != len(fields):
        raise SettingsError(f"campo {key}: campi delle righe non ammessi")
    return {"fields": fields, "max_items": max_items}


def validate_settings(fields: Iterable[Field], values: Any) -> dict[str, Any]:
    """Restituisce tutte le impostazioni validate, completando le mancanti con il valore predefinito."""
    if not isinstance(values, Mapping):
        raise SettingsError("le impostazioni devono essere un oggetto")
    known = {field.key: field for field in fields}
    unknown = sorted(str(key) for key in values if key not in known)
    if unknown:
        raise SettingsError(f"impostazioni sconosciute: {', '.join(repr(key[:32]) for key in unknown[:5])}")
    # Si valida anche il predefinito: di un elenco si ottiene così una copia, mai l'oggetto del manifest.
    return {key: field.validate(values.get(key, field.default)) for key, field in known.items()}
