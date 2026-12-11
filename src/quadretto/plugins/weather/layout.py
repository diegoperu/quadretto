"""Disegno della schermata del meteo: oggi in grande e i tre giorni successivi (D33)."""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass

from PIL import Image, ImageDraw

from quadretto.core.imaging import BLACK, BLUE, RED
from quadretto.core.text import draw_fitted, new_canvas

from .icons import describe, draw_icon
from .openmeteo import Current, Day, Place

MARGIN = 28
NEXT_DAYS = 3
_WEEKDAYS = ("Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica")


@dataclass(frozen=True)
class WeatherView:
    place: Place
    current: Current
    days: tuple[Day, ...]  # il primo è oggi
    fetched_at: dt.datetime
    stale: bool  # dati non aggiornati: la rete o il servizio non hanno risposto


def whole(value: float) -> int:
    # Arrotondamento "da scuola" (14,5 -> 15): round() di Python arrotonda al pari.
    return math.floor(value + 0.5)


def degrees(value: float) -> str:
    return f"{whole(value)}°"


def _decimal(value: float) -> str:
    return f"{abs(value):.2f}".replace(".", ",")


def coordinates(place: Place) -> str:
    north = "N" if place.latitude >= 0 else "S"
    east = "E" if place.longitude >= 0 else "O"
    return f"{_decimal(place.latitude)}° {north}  {_decimal(place.longitude)}° {east}"


def day_name(day: dt.date, today: dt.date) -> str:
    return "Domani" if day == today + dt.timedelta(days=1) else _WEEKDAYS[day.weekday()]


def freshness(view: WeatherView, now: dt.datetime) -> str:
    stamp = view.fetched_at.astimezone(now.tzinfo)
    clock = stamp.strftime("%H:%M")
    if not view.stale:
        return f"aggiornato alle {clock}"
    if stamp.date() == now.date():
        return f"dati delle {clock}"
    return f"dati del {stamp.day}/{stamp.month} {clock}"


def _header(draw: ImageDraw.ImageDraw, view: WeatherView, now: dt.datetime, width: int) -> None:
    right = width - MARGIN
    draw_fitted(draw, (MARGIN, 38), view.place.name, 40, BLACK, 470, bold=True, anchor="lm")
    zone = ", ".join(part for part in (view.place.region, view.place.country) if part)
    detail = f"{zone} · {coordinates(view.place)}" if zone else coordinates(view.place)
    draw_fitted(draw, (MARGIN, 80), detail, 22, BLACK, 520, anchor="lm")
    draw_fitted(
        draw, (right, 38), freshness(view, now), 24, RED if view.stale else BLACK, 230, bold=view.stale, anchor="rm"
    )


def _today(image: Image.Image, draw: ImageDraw.ImageDraw, view: WeatherView, width: int) -> None:
    current, today = view.current, view.days[0]
    label, sky = describe(current.code)
    image.paste(draw_icon(sky, 200, night=not current.is_day), (MARGIN - 8, 108))
    draw_fitted(draw, (240, 212), degrees(current.temperature), 150, BLACK, 250, bold=True, anchor="lm")

    column, usable = 510, width - MARGIN - 510
    lines = [
        (label, 34, BLACK, True),
        (f"Percepita {degrees(current.apparent)}", 28, BLACK, False),
        (f"Max {degrees(today.high)} · Min {degrees(today.low)}", 28, BLACK, False),
        (f"Pioggia {today.rain}%" if today.rain is not None else "", 28, BLUE, False),
        (f"Vento {whole(current.wind)} km/h", 28, BLACK, False),
    ]
    for index, (text, size, colour, bold) in enumerate(lines):
        draw_fitted(draw, (column, 132 + index * 42), text, size, colour, usable, bold=bold, anchor="lm")


def _next_days(image: Image.Image, draw: ImageDraw.ImageDraw, view: WeatherView, width: int, height: int) -> None:
    top = 326
    draw.line((MARGIN, top, width - MARGIN, top), fill=BLACK, width=2)
    card = (width - 2 * MARGIN) // NEXT_DAYS
    for index, day in enumerate(view.days[1 : NEXT_DAYS + 1]):
        left = MARGIN + index * card
        if index:
            draw.line((left, top + 16, left, height - 16), fill=BLACK, width=2)
        draw_fitted(draw, (left + card // 2, top + 28), day_name(day.date, view.days[0].date), 28, BLACK,
                    card - 20, bold=True)
        image.paste(draw_icon(describe(day.code)[1], 96), (left + 8, top + 48))
        text_left = left + 116
        span = card - 124
        high_width = draw_fitted(draw, (text_left, top + 86), degrees(day.high), 36, BLACK, span // 2, bold=True,
                                 anchor="lm")
        draw_fitted(draw, (text_left + high_width + 10, top + 86), degrees(day.low), 30, BLUE,
                    span - high_width - 10, anchor="lm")
        if day.rain is not None:
            draw_fitted(draw, (text_left, top + 124), f"pioggia {day.rain}%", 22, BLUE, span, anchor="lm")


def draw_weather(size: tuple[int, int], view: WeatherView, now: dt.datetime) -> Image.Image:
    image, draw = new_canvas(size)
    width, height = size
    _header(draw, view, now, width)
    _today(image, draw, view, width)
    _next_days(image, draw, view, width, height)
    return image
