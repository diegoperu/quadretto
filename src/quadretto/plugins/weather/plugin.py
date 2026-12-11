"""Plugin meteo: località cercata una volta (D32), previsioni da Open-Meteo con memoria per quando la rete manca."""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Mapping
from typing import Any

from PIL import Image

from quadretto.core.errors import PluginError, QuadrettoError
from quadretto.core.plugin import Plugin, RenderContext

from .layout import WeatherView, draw_weather
from .openmeteo import Forecast, OpenMeteo, Place, parse_forecast, parse_place

# Sotto quest'età le previsioni salvate si usano senza chiedere di nuovo (il servizio aggiorna ogni 15 minuti).
FRESH_FOR = dt.timedelta(minutes=10)
# Se la rete non risponde si mostrano le ultime previsioni, segnate come vecchie, finché non superano quest'età.
USABLE_FOR = dt.timedelta(hours=12)
MIN_NAME_LENGTH = 2
MAX_NAME_LENGTH = 60
COUNTRIES = {"IT": "IT", "ALL": None}

log = logging.getLogger(__name__)


def parse_query(text: str) -> tuple[str, str]:
    """"Città" oppure "Città, zona": la zona (provincia, regione o paese) sceglie tra località omonime."""
    name, _, hint = text.partition(",")
    name, hint = name.strip(), hint.strip()
    if not MIN_NAME_LENGTH <= len(name) <= MAX_NAME_LENGTH:
        raise PluginError("scrivi il nome della città nelle impostazioni del meteo")
    return name, hint


def _timestamp(value: Any) -> dt.datetime | None:
    if not isinstance(value, str):
        return None
    try:
        stamp = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    return stamp if stamp.tzinfo is not None else None


class WeatherPlugin(Plugin):
    def __init__(self, source: OpenMeteo | None = None) -> None:
        self._source = source or OpenMeteo()

    def render(self, context: RenderContext, settings: Mapping[str, Any]) -> Image.Image:
        name, hint = parse_query(settings["city"])
        place = self._place(context.state, [name, hint, settings["country"]])
        forecast, fetched_at, stale = self._forecast(context.state, place, context.now)
        days = forecast.from_day(context.now.date())
        if not days:
            raise PluginError("previsioni del meteo non disponibili per oggi")
        view = WeatherView(place=place, current=forecast.current, days=days, fetched_at=fetched_at, stale=stale)
        return draw_weather(context.size, view, context.now)

    def _place(self, state: dict[str, Any], query: list[str]) -> Place:
        if state.get("query") == query:
            try:
                return parse_place(state.get("place"))
            except QuadrettoError:
                log.warning("località salvata non valida: la cerco di nuovo")
        name, hint, country = query
        try:
            place = self._source.find_place(name, hint, COUNTRIES[country])
        except PluginError:
            raise
        except QuadrettoError as error:
            raise PluginError("meteo non disponibile: rete o servizio non raggiungibili") from error
        # Cambiando località, le previsioni salvate non valgono più.
        state.clear()
        state["query"] = query
        state["place"] = place.raw()
        return place

    def _saved(self, state: dict[str, Any]) -> tuple[Forecast, dt.datetime] | None:
        fetched_at = _timestamp(state.get("fetched_at"))
        if fetched_at is None or "forecast" not in state:
            return None
        try:
            return parse_forecast(state["forecast"]), fetched_at
        except QuadrettoError:
            log.warning("previsioni salvate non valide: ignorate")
            return None

    def _forecast(
        self, state: dict[str, Any], place: Place, now: dt.datetime
    ) -> tuple[Forecast, dt.datetime, bool]:
        saved = self._saved(state)
        if saved and dt.timedelta(0) <= now - saved[1] < FRESH_FOR:
            return saved[0], saved[1], False
        try:
            forecast = self._source.forecast(place)
        except QuadrettoError as error:
            if saved and dt.timedelta(0) <= now - saved[1] < USABLE_FOR:
                log.warning("meteo non aggiornato, uso le previsioni delle %s: %s", saved[1].isoformat(), error)
                return saved[0], saved[1], True
            raise PluginError("meteo non disponibile: rete o servizio non raggiungibili") from error
        state["forecast"] = forecast.raw
        state["fetched_at"] = now.isoformat()
        return forecast, now, False


def create_plugin() -> Plugin:
    return WeatherPlugin()
