"""Luna e sole (roadmap 5): la città si cerca una volta, tutto il resto si calcola sul posto."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Mapping
from typing import Any

from PIL import Image

from quadretto.core.dates import day_month
from quadretto.core.places import Place, find_place, remembered_place
from quadretto.core.plugin import Plugin, RenderContext

from .astro import PhaseEvent, Quarter, Sky, SunDay, illuminated_fraction, phase_events, sun_day
from .layout import SkyView, draw_sky

Find = Callable[[str, str, str | None], Place]
# Da UTC all'ora di casa, con le regole (ora legale) valide in quell'istante.
ToLocal = Callable[[dt.datetime], dt.datetime]

_PRINCIPAL = {
    Quarter.NEW: "Luna nuova", Quarter.FIRST: "Primo quarto",
    Quarter.FULL: "Luna piena", Quarter.LAST: "Ultimo quarto",
}
# Nome della fase dopo una principale e prima della successiva.
_BETWEEN = {
    Quarter.NEW: "Falce crescente", Quarter.FIRST: "Gibbosa crescente",
    Quarter.FULL: "Gibbosa calante", Quarter.LAST: "Falce calante",
}


def moon_today(today: dt.date, events: list[PhaseEvent], to_local: ToLocal) -> tuple[str, bool, str]:
    """(nome della fase, crescente, prossima luna piena o nuova). `events` copre il mese prima e quello dopo."""
    days = [(to_local(event.moment).date(), event.quarter) for event in events]
    on_today = next((quarter for day, quarter in days if day == today), None)
    last = [quarter for day, quarter in days if day <= today][-1]
    name = _PRINCIPAL[on_today] if on_today is not None else _BETWEEN[last]
    waxing = last in (Quarter.NEW, Quarter.FIRST)
    day, quarter = next((d, q) for d, q in days if d > today and q in (Quarter.NEW, Quarter.FULL))
    label = "Luna piena" if quarter is Quarter.FULL else "Luna nuova"
    return name, waxing, f"{label} il {day_month(day)}"


def _clock(moment: dt.datetime) -> str:
    # Al minuto più vicino, come nelle effemeridi.
    return (moment + dt.timedelta(seconds=30)).strftime("%H:%M")


def _duration(length: dt.timedelta) -> str:
    hours, minutes = divmod(round(length.total_seconds() / 60), 60)
    return f"{hours} h {minutes:02d} min"


def _change(today: SunDay, yesterday: SunDay) -> str:
    minutes = round((today.length - yesterday.length).total_seconds() / 60)
    if minutes == 0:
        return "come ieri"
    return f"{'+' if minutes > 0 else '−'}{abs(minutes)} min rispetto a ieri"


def sky_view(place: Place, now: dt.datetime, to_local: ToLocal) -> SkyView:
    today = now.date()
    sun = sun_day(today, place.latitude, place.longitude)
    # La frazione illuminata si prende a mezzogiorno: così l'immagine è la stessa per tutto il giorno.
    noon = dt.datetime.combine(today, dt.time(12), tzinfo=now.tzinfo)
    events = phase_events(noon - dt.timedelta(days=40), noon + dt.timedelta(days=40))
    phase_name, waxing, next_phase = moon_today(today, events, to_local)
    normal = sun.sky is Sky.NORMAL
    return SkyView(
        city=place.name,
        sunrise=_clock(to_local(sun.sunrise)) if normal else None,
        sunset=_clock(to_local(sun.sunset)) if normal else None,
        sun_note="" if normal else (
            "Il sole non tramonta" if sun.sky is Sky.ALWAYS_UP else "Il sole non sorge"
        ),
        day_length=_duration(sun.length),
        change=_change(sun, sun_day(today - dt.timedelta(days=1), place.latitude, place.longitude)),
        phase_name=phase_name,
        illumination=illuminated_fraction(noon),
        waxing=waxing,
        southern=place.latitude < 0,
        next_phase=next_phase,
    )


class SunMoonPlugin(Plugin):
    def __init__(self, find: Find = find_place, to_local: ToLocal = dt.datetime.astimezone) -> None:
        self._find = find
        self._to_local = to_local

    def render(self, context: RenderContext, settings: Mapping[str, Any]) -> Image.Image:
        place = remembered_place(
            context.state, settings["city"], settings["country"], self._find,
            "città non ancora trovata: rete o servizio non raggiungibili",
        )
        return draw_sky(context.size, sky_view(place, context.now, self._to_local))


def create_plugin() -> Plugin:
    return SunMoonPlugin()
