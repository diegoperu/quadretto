"""Calendario: scarica il file iCal, tiene gli eventi dei prossimi giorni e li disegna come agenda.

La memoria dell'elemento contiene gli eventi (non l'indirizzo, solo la sua impronta per accorgersi se cambia): per 15
minuti si riusano senza scaricare; se la rete manca si mostrano gli ultimi, fino a 24 ore, con «dati delle HH:MM».
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
from collections.abc import Mapping
from typing import Any

from PIL import Image

from quadretto.core.errors import NothingToShow, PluginError
from quadretto.core.imaging import BLACK, BLUE, GREEN, ORANGE, RED
from quadretto.core.net import NetworkError
from quadretto.core.plugin import Plugin, RenderContext

from . import layout
from .events import MAX_EVENTS, MAX_TITLE_LENGTH, CalendarError, Event, ToLocal, clean_title, first_day, read_events
from .source import AddressError, CalendarAddress, fetch_calendar, parse_address

log = logging.getLogger(__name__)

_COLOURS = {"red": RED, "blue": BLUE, "green": GREEN, "orange": ORANGE, "black": BLACK}
MAX_DAYS = 14
FRESH_FOR = dt.timedelta(minutes=15)
STALE_FOR = dt.timedelta(hours=24)
HIDDEN_TITLE = "Impegno"
ALL_DAY = "Tutto il giorno"
ONGOING = "In corso"


def _store(event: Event) -> dict[str, Any]:
    return {"start": event.start.isoformat(), "end": event.end.isoformat(), "all_day": event.all_day,
            "title": event.title}


def _load_event(raw: Any) -> Event:
    """Rilegge un evento dalla memoria con gli stessi controlli di un file nuovo; `ValueError` se non torna."""
    if not isinstance(raw, dict) or set(raw) != {"start", "end", "all_day", "title"}:
        raise ValueError("evento non valido")
    title, all_day = raw["title"], raw["all_day"]
    if not isinstance(title, str) or type(all_day) is not bool or clean_title(title) != title:
        raise ValueError("evento non valido")
    if not isinstance(raw["start"], str) or not isinstance(raw["end"], str):
        raise ValueError("evento non valido")
    if all_day:
        return Event(dt.date.fromisoformat(raw["start"]), dt.date.fromisoformat(raw["end"]), title, True)
    start, end = dt.datetime.fromisoformat(raw["start"]), dt.datetime.fromisoformat(raw["end"])
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("evento non valido")
    return Event(start, end, title, False)


def _saved(memory: Mapping[str, Any], source: str, now: dt.datetime) -> tuple[dt.datetime, list[Event]] | None:
    """Gli ultimi eventi ricordati per questo indirizzo, se ci sono, sono di oggi o ieri e sono validi."""
    try:
        if memory.get("source") != source:
            return None
        fetched = dt.datetime.fromisoformat(memory["fetched_at"])
        raw = memory["events"]
        if fetched.tzinfo is None or not isinstance(raw, list) or len(raw) > MAX_EVENTS:
            return None
        if not dt.timedelta(0) <= now - fetched <= STALE_FOR:
            return None
        return fetched, [_load_event(item) for item in raw]
    except (KeyError, ValueError, TypeError):
        log.warning("calendario salvato non valido: lo scarico di nuovo")
        return None


def _rows_by_day(events: list[Event], now: dt.datetime, days: int, show_titles: bool) -> list[layout.AgendaDay]:
    today = now.date()
    last = today + dt.timedelta(days=days - 1)
    rows: dict[dt.date, list[layout.AgendaRow]] = {}
    for event in events:
        if not event.all_day and event.end <= now:
            continue  # già finito
        start = first_day(event, now)
        title = event.title if show_titles else HIDDEN_TITLE
        if event.all_day:
            end = event.end if isinstance(event.end, dt.date) and not isinstance(event.end, dt.datetime) else start
            # Fino all'ultimo giorno mostrato: un evento «eterno» non deve generare milioni di giorni.
            end = min(end, last + dt.timedelta(days=1))
            for n in range(max(1, (end - start).days)):
                day = start + dt.timedelta(days=n)
                if day <= last:
                    rows.setdefault(day, []).append(layout.AgendaRow(ALL_DAY, title))
        elif start <= last:
            when = ONGOING if event.start.date() < today else event.start.strftime("%H:%M")
            rows.setdefault(start, []).append(layout.AgendaRow(when, title))
    return [layout.AgendaDay(day, tuple(items)) for day, items in sorted(rows.items())]


class CalendarPlugin(Plugin):
    def __init__(self, fetch=fetch_calendar, to_local: ToLocal = dt.datetime.astimezone) -> None:
        self._fetch = fetch
        self._to_local = to_local

    def check(self, settings: Mapping[str, Any], today: dt.date) -> list[str]:
        if not settings["url"].strip():
            return []
        try:
            parse_address(settings["url"])
        except AddressError as error:
            return [str(error)]
        return []

    def _events(self, context: RenderContext, address: CalendarAddress, source: str) -> tuple[list[Event], str | None]:
        """(eventi, etichetta dei dati vecchi o None)."""
        now, memory = context.now, context.state
        saved = _saved(memory, source, now)
        if saved and now - saved[0] < FRESH_FOR and saved[0].date() == now.date():
            return saved[1], None
        try:
            events = read_events(self._fetch(address), now, MAX_DAYS, self._to_local)
        except (NetworkError, CalendarError) as error:
            if saved is None:
                raise PluginError(
                    "Il calendario non è raggiungibile." if isinstance(error, NetworkError) else str(error)
                ) from None
            log.warning("calendario non aggiornato, uso i dati delle %s", saved[0].isoformat())
            return saved[1], f"dati delle {self._to_local(saved[0]).strftime('%H:%M')}"
        memory.clear()
        memory.update(source=source, fetched_at=now.isoformat(), events=[_store(event) for event in events])
        return events, None

    def render(self, context: RenderContext, settings: Mapping[str, Any]) -> Image.Image:
        url = settings["url"].strip()
        if not url:
            raise NothingToShow("indirizzo del calendario non ancora inserito")
        try:
            address = parse_address(url)
        except AddressError as error:
            raise PluginError(str(error)) from None
        source = hashlib.sha256(url.encode()).hexdigest()[:16]
        events, stale = self._events(context, address, source)
        days = _rows_by_day(events, context.now, settings["days"], settings["show_titles"])
        name = " ".join(settings["name"].split())[:MAX_TITLE_LENGTH] or "Calendario"
        return layout.agenda(context.size, name, days, context.now.date(), settings["days"],
                             _COLOURS[settings["colour"]], stale)


def create_plugin() -> Plugin:
    return CalendarPlugin()
