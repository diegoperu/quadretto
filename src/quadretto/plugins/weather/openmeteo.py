"""Open-Meteo (D6): ricerca della località e previsioni, con validazione a whitelist di ogni valore ricevuto.

Le risposte validate si possono salvare così come sono (`raw`) e rileggere con le stesse funzioni: la memoria del
plugin passa dagli stessi controlli dei dati arrivati dalla rete.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from quadretto.core.net import fetch_json
# La ricerca della località è comune (serve anche a luna e sole): qui si riesporta per chi la usava da qui.
from quadretto.core.places import (
    GEOCODING_HOST,
    Fetch,
    InvalidData,
    Place,
    choose_place,
    find_place,
    parse_place,
)

FORECAST_HOST = "api.open-meteo.com"
FORECAST_DAYS = 4

CURRENT_FIELDS = ("temperature_2m", "apparent_temperature", "weather_code", "is_day", "wind_speed_10m")
DAILY_FIELDS = ("weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_probability_max")

@dataclass(frozen=True)
class Current:
    temperature: float
    apparent: float
    code: int
    is_day: bool
    wind: float


@dataclass(frozen=True)
class Day:
    date: dt.date
    code: int
    high: float
    low: float
    rain: int | None


@dataclass(frozen=True)
class Forecast:
    current: Current
    days: tuple[Day, ...]
    raw: dict[str, Any]

    def from_day(self, today: dt.date) -> tuple[Day, ...]:
        """I giorni da `today` in poi; vuoto se le previsioni non coprono oggi."""
        for index, day in enumerate(self.days):
            if day.date == today:
                return self.days[index:]
        return ()


def _number(value: Any, low: float, high: float) -> float:
    # type() e non isinstance(): True e False non sono numeri.
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise InvalidData("previsioni con valori non validi")
    return float(value)


def _code(value: Any) -> int:
    if type(value) is not int or not 0 <= value <= 99:
        raise InvalidData("previsioni con codici non validi")
    return value


def _mapping(value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise InvalidData("risposta del meteo non valida")
    return value


def _series(daily: Mapping[str, Any], key: str, length: int) -> Sequence[Any]:
    values = daily.get(key)
    if not isinstance(values, list) or len(values) != length:
        raise InvalidData("previsioni giornaliere incomplete")
    return values


def parse_forecast(data: Any) -> Forecast:
    body = _mapping(data)
    current_raw = _mapping(body.get("current"))
    daily_raw = _mapping(body.get("daily"))
    current = Current(
        temperature=_number(current_raw.get("temperature_2m"), -90, 70),
        apparent=_number(current_raw.get("apparent_temperature"), -100, 80),
        code=_code(current_raw.get("weather_code")),
        is_day=_number(current_raw.get("is_day"), 0, 1) == 1,
        wind=_number(current_raw.get("wind_speed_10m"), 0, 500),
    )

    times = daily_raw.get("time")
    if not isinstance(times, list) or not 0 < len(times) <= 16:
        raise InvalidData("previsioni giornaliere incomplete")
    length = len(times)
    codes, highs, lows, rains = (_series(daily_raw, key, length) for key in DAILY_FIELDS)
    days = []
    for index, stamp in enumerate(times):
        if not isinstance(stamp, str) or len(stamp) != 10:
            raise InvalidData("previsioni con date non valide")
        try:
            date = dt.date.fromisoformat(stamp)
        except ValueError:
            raise InvalidData("previsioni con date non valide") from None
        rain = rains[index]
        days.append(
            Day(
                date=date,
                code=_code(codes[index]),
                high=_number(highs[index], -90, 70),
                low=_number(lows[index], -90, 70),
                rain=None if rain is None else int(_number(rain, 0, 100)),
            )
        )

    # Si conserva solo ciò che serve: la memoria del plugin resta piccola e rileggibile con questa stessa funzione.
    raw = {
        "current": {key: current_raw[key] for key in CURRENT_FIELDS},
        "daily": {"time": list(times), **{key: list(daily_raw[key]) for key in DAILY_FIELDS}},
    }
    return Forecast(current=current, days=tuple(days), raw=raw)


class OpenMeteo:
    def __init__(self, fetch: Fetch = fetch_json) -> None:
        self._fetch = fetch

    def find_place(self, name: str, hint: str, country_code: str | None) -> Place:
        return find_place(name, hint, country_code, self._fetch)

    def forecast(self, place: Place) -> Forecast:
        params = {
            "latitude": f"{place.latitude:.4f}",
            "longitude": f"{place.longitude:.4f}",
            "current": ",".join(CURRENT_FIELDS),
            "daily": ",".join(DAILY_FIELDS),
            "timezone": "auto",
            "forecast_days": FORECAST_DAYS,
            "wind_speed_unit": "kmh",
        }
        return parse_forecast(self._fetch(FORECAST_HOST, "/v1/forecast", params))
