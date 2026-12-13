"""Ricorrenze annuali: sceglie quale mostrare a questo giro. Tornano sempre, quindi non scadono mai."""

from __future__ import annotations

import calendar
import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from PIL import Image

from quadretto.core.dates import day_month
from quadretto.core.errors import NothingToShow
from quadretto.core.plugin import Plugin, RenderContext

from . import layout

# Un anno bisestile qualunque, per le date senza anno.
_LEAP_YEAR = 2000


@dataclass(frozen=True)
class Event:
    key: str
    days: int
    # Con quanto anticipo comincia a comparire.
    notice: int
    draw: Callable[[tuple[int, int]], Image.Image]


def next_date(today: dt.date, month: int, day: int) -> dt.date:
    """La prossima volta (oggi compreso). Il 29 febbraio si festeggia il 28 negli anni non bisestili."""
    for year in (today.year, today.year + 1):
        shown = 28 if (month, day) == (2, 29) and not calendar.isleap(year) else day
        target = dt.date(year, month, shown)
        if target >= today:
            break
    return target


def _holiday(
    key: str, today: dt.date, month: int, day: int, notice: int, draw: Callable[..., Image.Image]
) -> Event:
    target = next_date(today, month, day)
    days = (target - today).days
    return Event(key, days, notice, lambda size: draw(size, target, days))


def _entry(row: Mapping[str, Any], today: dt.date, notice: int) -> Event | None:
    name, month, day = row["name"].strip(), int(row["month"]), row["day"]
    try:
        target = next_date(today, month, day)
    except ValueError:
        return None  # data inesistente scritta a mano nel file: la web non la accetta
    if not name:
        return None
    days = (target - today).days
    key = f"{row['kind']}:{month}-{day}:{name}"
    if row["kind"] == "birthday":
        age = target.year - row["year"] if row["year"] != "" and row["year"] < target.year else None
        return Event(key, days, notice, lambda size: layout.birthday(size, name, target, days, age))
    return Event(key, days, notice, lambda size: layout.other(size, name, target, days))


def upcoming(settings: Mapping[str, Any], today: dt.date) -> list[Event]:
    """Tutte le ricorrenze attive, dalla più vicina."""
    events = []
    if settings["christmas"]:
        events.append(_holiday("christmas", today, 12, 25, settings["christmas_days"], layout.christmas))
    if settings["new_year"]:
        events.append(_holiday("new_year", today, 1, 1, settings["new_year_days"], layout.new_year))
    events.extend(filter(None, (_entry(row, today, settings["entry_days"]) for row in settings["entries"])))
    return sorted(events, key=lambda event: (event.days, event.key))


def _take_turn(due: list[Event], memory: dict[str, Any], today: dt.date) -> Event:
    """Una per turno; ogni giorno si ricomincia dalla più vicina, quindi da quelle di oggi."""
    keys = [event.key for event in due]
    last = memory.get("last")
    position = keys.index(last) + 1 if memory.get("day") == today.isoformat() and last in keys else 0
    chosen = due[position % len(due)]
    memory.update(day=today.isoformat(), last=chosen.key)
    return chosen


class RecurrencesPlugin(Plugin):
    def check(self, settings: Mapping[str, Any], today: dt.date) -> list[str]:
        problems = []
        for row in settings["entries"]:
            name, year = row["name"].strip(), row["year"]
            if not name:
                problems.append("Serve un nome o un titolo.")
            try:
                dt.date(year or _LEAP_YEAR, int(row["month"]), row["day"])
            except ValueError:
                problems.append(f"{name or 'La voce'}: questa data non esiste.")
            if year != "" and year > today.year:
                problems.append(f"{name or 'La voce'}: l'anno di nascita non può essere nel futuro.")
        return problems

    def describe_row(self, key: str, row: Mapping[str, Any]) -> tuple[Any, str, str]:
        month, day = int(row["month"]), row["day"]
        kind = "compleanno" if row["kind"] == "birthday" else "altro"
        try:
            when = day_month(dt.date(_LEAP_YEAR, month, day))
        except ValueError:
            when = f"{day}/{month}"
        born = f" · {row['year']}" if row["kind"] == "birthday" and row["year"] != "" else ""
        return (month, day, row["name"].lower()), row["name"], f"{when} · {kind}{born}"

    def render(self, context: RenderContext, settings: Mapping[str, Any]) -> Image.Image:
        today = context.now.date()
        events = upcoming(settings, today)
        if context.preview:
            if not events:
                raise NothingToShow("nessuna ricorrenza impostata")
            return events[0].draw(context.size)
        due = [event for event in events if event.days <= event.notice]
        if not due:
            raise NothingToShow("nessuna ricorrenza in arrivo")
        return _take_turn(due, context.state, today).draw(context.size)


def create_plugin() -> Plugin:
    return RecurrencesPlugin()
