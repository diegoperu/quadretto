"""Conto alla rovescia verso una data."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from typing import Any

from PIL import Image

from quadretto.core.errors import NothingToShow
from quadretto.core.imaging import BLACK, BLUE, GREEN, ORANGE, RED
from quadretto.core.plugin import Plugin, RenderContext
from quadretto.core.text import draw_centered, new_canvas

_COLOURS = {"red": RED, "blue": BLUE, "green": GREEN, "orange": ORANGE, "black": BLACK}
_MONTHS = (
    "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
    "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
)
_MARGIN = 20


def long_date(day: dt.date) -> str:
    number = "1°" if day.day == 1 else str(day.day)
    return f"{number} {_MONTHS[day.month - 1]} {day.year}"


class CountdownPlugin(Plugin):
    def expired(self, settings: Mapping[str, Any], today: dt.date) -> bool:
        return today > dt.date.fromisoformat(settings["date"])

    def initial_settings(self, today: dt.date) -> Mapping[str, Any]:
        # Come il titolo predefinito: il prossimo Capodanno.
        return {"date": dt.date(today.year + 1, 1, 1).isoformat()}

    def render(self, context: RenderContext, settings: Mapping[str, Any]) -> Image.Image:
        target = dt.date.fromisoformat(settings["date"])
        days = (target - context.now.date()).days
        if self.expired(settings, context.now.date()):
            raise NothingToShow("la data è passata")

        accent = _COLOURS[settings["colour"]]
        image, draw = new_canvas(context.size)
        width, height = context.size
        centre, usable = width // 2, width - 2 * _MARGIN

        draw_centered(draw, (centre, 70), settings["title"], 64, BLACK, usable, bold=True)
        if days == 0:
            draw_centered(draw, (centre, height // 2 + 10), "È oggi!", 150, accent, usable, bold=True)
        else:
            draw_centered(draw, (centre, 225), str(days), 210, accent, usable, bold=True)
            draw_centered(draw, (centre, 365), "giorno" if days == 1 else "giorni", 52, BLACK, usable)
        draw_centered(draw, (centre, height - 40), long_date(target), 34, BLACK, usable)
        return image


def create_plugin() -> Plugin:
    return CountdownPlugin()
