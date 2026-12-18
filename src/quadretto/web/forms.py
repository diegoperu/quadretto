"""Dai campi dello schema (manifest e impostazioni generali) ai valori dei moduli HTML, e ritorno.

Un modulo HTML invia solo testi: qui diventano i tipi dello schema con regole strette, poi decide `Field.validate`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from ..core.errors import SettingsError
from ..core.schema import Field

_INTEGER = re.compile(r"-?[0-9]{1,9}")
# Accetta anche la virgola, come si scrive in italiano.
_DECIMAL = re.compile(r"-?[0-9]{1,6}(?:[.,][0-9]{1,4})?")
MAX_RAW_LENGTH = 1000
CHECKED = "1"
# Accanto a un campo riservato: la casella "togli il valore salvato".
CLEAR_SUFFIX = "__togli"


def input_name(prefix: str, field: Field) -> str:
    return f"{prefix}{field.key}"


def _convert(field: Field, raw: str | None) -> Any:
    if field.type == "bool":
        return raw == CHECKED
    if raw is None:
        raise SettingsError(f"{field.label}: campo mancante")
    if field.optional and not raw.strip():
        return ""
    if len(raw) > MAX_RAW_LENGTH:
        raise SettingsError(f"{field.label}: troppo lungo")
    if field.type == "int":
        if not _INTEGER.fullmatch(raw.strip()):
            raise SettingsError(f"{field.label}: serve un numero intero")
        return int(raw.strip())
    if field.type == "float":
        if not _DECIMAL.fullmatch(raw.strip()):
            raise SettingsError(f"{field.label}: serve un numero")
        return float(raw.strip().replace(",", "."))
    if field.type in ("string", "text"):
        # I browser inviano gli a capo come "\r\n": nel file se ne conserva uno solo.
        return raw.replace("\r\n", "\n").strip()
    return raw.strip()


def read_fields(
    fields: Iterable[Field], form: Mapping[str, str], prefix: str = ""
) -> tuple[dict[str, Any], dict[str, str]]:
    """(valori validati, errori per chiave). Se ci sono errori i valori non vanno salvati."""
    values: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for field in fields:
        if field.type == "list":
            continue  # gli elenchi si modificano riga per riga (views_lists)
        if field.type == "secret":
            # Il valore salvato non si rimostra mai: un campo vuoto lo lascia com'è, solo la casella lo toglie.
            if not form.get(input_name(prefix, field), "").strip():
                if form.get(input_name(prefix, field) + CLEAR_SUFFIX) == CHECKED:
                    values[field.key] = ""
                continue
        try:
            values[field.key] = field.validate(_convert(field, form.get(input_name(prefix, field))))
        except SettingsError as error:
            errors[field.key] = str(error)
    return values, errors


def display_value(field: Field, value: Any) -> str:
    """Valore da rimettere nel campo del modulo."""
    if field.type == "float":
        return f"{value:g}"
    if field.type == "bool":
        return CHECKED if value else ""
    if field.type == "secret":
        return ""  # per costruzione: nessun modulo contiene un valore riservato
    return str(value)
