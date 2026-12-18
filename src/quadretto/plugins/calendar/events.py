"""Dal file iCal agli eventi da mostrare.

Il file arriva da fuori ed è non fidato: chiunque può invitare a un evento, e una regola di ripetizione ostile
(es. «ogni secondo dal 2020») bloccherebbe per minuti la libreria che le espande. Per questo, PRIMA di darle il
calendario, si tolgono gli eventi riservati e quelli con ripetizioni fuori dai limiti qui sotto.
"""

from __future__ import annotations

import datetime as dt
import logging
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import icalendar
import recurring_ical_events

log = logging.getLogger(__name__)

MAX_VEVENTS = 20_000
MAX_EVENTS = 50
MAX_TITLE_LENGTH = 80
MAX_PERIODS = 20_000
MAX_LIST_ENTRIES = 62
MAX_DATE_VALUES = 2_000
# Ripetizioni ammesse: niente frequenze sotto il giorno né parti che moltiplicano i candidati.
ALLOWED_FREQUENCIES = {"DAILY": 1, "WEEKLY": 7, "MONTHLY": 28, "YEARLY": 365}
ALLOWED_RULE_PARTS = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST"}
HIDDEN_CLASSES = {"PRIVATE", "CONFIDENTIAL"}
UNTITLED = "Senza titolo"

ToLocal = Callable[[dt.datetime], dt.datetime]


class CalendarError(Exception):
    """File non leggibile o fuori dai limiti. Il messaggio è sicuro da mostrare."""


@dataclass(frozen=True)
class Event:
    start: dt.datetime | dt.date
    end: dt.datetime | dt.date
    title: str
    all_day: bool


def clean_title(raw: object) -> str:
    """Testo su una riga sola, senza caratteri di controllo né di direzione, al massimo `MAX_TITLE_LENGTH`."""
    text = "".join(" " if char.isspace() else char for char in str(raw))
    text = "".join(char for char in text if not unicodedata.category(char).startswith("C"))
    text = " ".join(text.split())
    if len(text) > MAX_TITLE_LENGTH:
        text = text[: MAX_TITLE_LENGTH - 1].rstrip() + "…"
    return text or UNTITLED


def _as_date(value: dt.datetime | dt.date) -> dt.date:
    return value.date() if isinstance(value, dt.datetime) else value


def _text_values(value: Any) -> list[str]:
    items = value if isinstance(value, list) else [value]
    return [str(item).upper() for item in items]


def _rule_is_safe(rule: Any, first_day: dt.date, window_start: dt.date) -> bool:
    if not hasattr(rule, "items"):
        return False
    if not set(rule) <= ALLOWED_RULE_PARTS:
        return False
    frequency = _text_values(rule.get("FREQ", []))
    if len(frequency) != 1 or frequency[0] not in ALLOWED_FREQUENCIES:
        return False
    if any(isinstance(values, list) and len(values) > MAX_LIST_ENTRIES for values in rule.values()):
        return False
    try:
        interval = int(_text_values(rule.get("INTERVAL", ["1"]))[0])
    except (ValueError, IndexError):
        return False
    if interval < 1:
        return False
    # Quante volte la libreria dovrebbe girare dalla prima occorrenza fino a oggi.
    periods = max(0, (window_start - first_day).days) / ALLOWED_FREQUENCIES[frequency[0]] / interval
    return periods <= MAX_PERIODS


def _count_dates(component: icalendar.Event, name: str) -> int:
    values = component.get(name, [])
    values = values if isinstance(values, list) else [values]
    return sum(len(getattr(item, "dts", [None])) for item in values)


def _is_usable(component: icalendar.Event, window_start: dt.date, window_end: dt.date) -> bool:
    """Falso per ciò che non va nemmeno espanso: troppo vecchio, troppo lontano o con ripetizioni pericolose."""
    start_property = component.get("DTSTART")
    if start_property is None:
        return False
    first = _as_date(start_property.dt)
    rules = component.get("RRULE")
    rules = [] if rules is None else rules if isinstance(rules, list) else [rules]
    if any(not _rule_is_safe(rule, first, window_start) for rule in rules):
        return False
    if _count_dates(component, "EXDATE") > MAX_DATE_VALUES or _count_dates(component, "RDATE") > MAX_DATE_VALUES:
        return False
    if rules or "RDATE" in component or "RECURRENCE-ID" in component:
        return True
    end_property = component.get("DTEND")
    last = _as_date(end_property.dt) if end_property is not None else first
    # Un giorno di margine per i fusi orari.
    return window_start - dt.timedelta(days=1) <= max(first, last) and first <= window_end + dt.timedelta(days=1)


def _hidden_uids(events: list[icalendar.Event]) -> set[str]:
    return {
        str(event.get("UID", ""))
        for event in events
        if str(event.get("CLASS", "")).upper() in HIDDEN_CLASSES
    }


def _timezone_is_safe(component: icalendar.cal.Component) -> bool:
    """Un fuso orario serve solo a leggere le ore: le sue regole sono annuali e non contiene eventi."""
    if any(True for _ in component.walk("VEVENT")):
        return False
    for part in component.subcomponents:
        rules = part.get("RRULE")
        rules = [] if rules is None else rules if isinstance(rules, list) else [rules]
        for rule in rules:
            if not hasattr(rule, "get") or _text_values(rule.get("FREQ", [])) != ["YEARLY"]:
                return False
            if any(isinstance(values, list) and len(values) > MAX_LIST_ENTRIES for values in rule.values()):
                return False
    return True


def _prepare(calendar: icalendar.Calendar, window_start: dt.date, window_end: dt.date) -> None:
    """Tiene solo i fusi orari sicuri e gli eventi da espandere (modifica `calendar`).

    Si ricostruisce l'elenco dei componenti invece di togliere quelli sospetti: un evento annidato dentro un altro
    componente (anche un altro evento) verrebbe trovato dalla libreria e sfuggirebbe ai controlli.
    """
    events = list(calendar.walk("VEVENT"))
    if len(events) > MAX_VEVENTS:
        raise CalendarError("Il calendario è troppo grande.")
    hidden = _hidden_uids(events)
    keep = []
    for component in calendar.subcomponents:
        if component.name == "VTIMEZONE":
            if _timezone_is_safe(component):
                keep.append(component)
            continue
        if component.name != "VEVENT" or len(component.walk("VEVENT")) != 1:
            continue  # tutto il resto non serve; un evento che ne contiene altri è sospetto
        uid = str(component.get("UID", ""))
        cancelled = str(component.get("STATUS", "")).upper() == "CANCELLED"
        if cancelled or (uid and uid in hidden) or str(component.get("CLASS", "")).upper() in HIDDEN_CLASSES:
            continue
        try:
            usable = _is_usable(component, window_start, window_end)
        except (ValueError, TypeError, AttributeError, KeyError):
            usable = False
        if usable:
            keep.append(component)
    calendar.subcomponents = keep


def _localize(value: dt.datetime | dt.date, to_local: ToLocal, now: dt.datetime) -> dt.datetime:
    """Un istante nel fuso di qui. Senza fuso (ora «fluttuante») si intende l'ora di qui."""
    if not isinstance(value, dt.datetime):
        return dt.datetime.combine(value, dt.time(), now.tzinfo)
    return to_local(value if value.tzinfo else value.replace(tzinfo=now.tzinfo))


def _to_event(component: icalendar.Event, to_local: ToLocal, now: dt.datetime) -> Event | None:
    start, end = component.start, component.end
    title = clean_title(component.get("SUMMARY", ""))
    if not isinstance(start, dt.datetime):
        return Event(start, _as_date(end), title, True)  # tutto il giorno: la fine è il giorno dopo l'ultimo
    local_start, local_end = _localize(start, to_local, now), _localize(end, to_local, now)
    if local_end <= now:
        return None  # già finito oggi
    return Event(local_start, local_end, title, False)


def read_events(data: bytes, now: dt.datetime, days: int, to_local: ToLocal = dt.datetime.astimezone) -> list[Event]:
    """Gli eventi da oggi per `days` giorni, in ordine di inizio, al massimo `MAX_EVENTS`."""
    if not data.lstrip(b"\xef\xbb\xbf \r\n\t").upper().startswith(b"BEGIN:VCALENDAR"):
        raise CalendarError("Il file non è un calendario.")
    window_start = now.date()
    window_end = window_start + dt.timedelta(days=days)
    try:
        calendar = icalendar.Calendar.from_ical(data)
        _prepare(calendar, window_start, window_end)
        start = dt.datetime.combine(window_start, dt.time(), now.tzinfo)
        found = recurring_ical_events.of(calendar, skip_bad_series=True).between(start, dt.timedelta(days=days))
        events = [event for event in (_to_event(item, to_local, now) for item in found) if event is not None]
    except CalendarError:
        raise
    except Exception as error:  # noqa: BLE001 - file non fidato: qualunque errore della libreria è «non leggibile»
        log.warning("calendario non leggibile (%s)", type(error).__name__)
        raise CalendarError("Il calendario non si riesce a leggere.") from None
    events.sort(key=lambda event: (first_day(event, now), not event.all_day, _instant(event), event.title))
    return events[:MAX_EVENTS]


def first_day(event: Event, now: dt.datetime) -> dt.date:
    """Il giorno sotto cui compare l'evento: quello d'inizio, o oggi se è già cominciato."""
    return max(_as_date(event.start), now.date())


def _instant(event: Event) -> float:
    return 0.0 if event.all_day else event.start.timestamp()
