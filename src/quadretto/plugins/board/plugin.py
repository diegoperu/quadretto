"""Lavagna: titolo e testo libero, con il corpo più grande che entra nello schermo."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from typing import Any

from PIL import Image, ImageDraw

from quadretto.core.errors import NothingToShow
from quadretto.core.imaging import BLACK, BLUE, GREEN, ORANGE, RED
from quadretto.core.plugin import Plugin, RenderContext
from quadretto.core.text import draw_fitted, fit_text, load_font, new_canvas

_COLOURS = {"red": RED, "blue": BLUE, "green": GREEN, "orange": ORANGE, "black": BLACK}
MARGIN = 40
TITLE_CENTRE_Y = 52
RULE_Y = 98
TEXT_TOP = 120
TEXT_BOTTOM_MARGIN = 28
MAX_SIZE = 120
MIN_SIZE = 28
STEP = 4
LINE_SPACING = 1.22


def fit(draw: ImageDraw.ImageDraw, text: str, width: int, height: int) -> tuple[int, list[str]]:
    """Il corpo più grande con cui il testo sta nel riquadro; se nemmeno il minimo basta, l'ultima riga finisce con «…»."""
    return fit_text(draw, text, width, height, MAX_SIZE, MIN_SIZE, STEP, LINE_SPACING)


class BoardPlugin(Plugin):
    def expired(self, settings: Mapping[str, Any], today: dt.date) -> bool:
        # Il giorno indicato è compreso; senza data il messaggio resta.
        return bool(settings["until"]) and today > dt.date.fromisoformat(settings["until"])

    def render(self, context: RenderContext, settings: Mapping[str, Any]) -> Image.Image:
        title, text = settings["title"].strip(), settings["text"].strip()
        if not title and not text:
            raise NothingToShow("la lavagna è vuota")
        if self.expired(settings, context.now.date()):
            raise NothingToShow("il messaggio è scaduto")
        image, draw = new_canvas(context.size)
        width, height = context.size
        usable = width - 2 * MARGIN

        top = MARGIN
        if title:
            draw_fitted(draw, (width // 2, TITLE_CENTRE_Y), title, 56, _COLOURS[settings["colour"]], usable, bold=True)
            draw.line((MARGIN, RULE_Y, width - MARGIN, RULE_Y), fill=BLACK, width=3)
            top = TEXT_TOP
        if text:
            box_height = height - top - TEXT_BOTTOM_MARGIN
            size, lines = fit(draw, text, usable, box_height)
            font = load_font(size)
            block = len(lines) * size * LINE_SPACING
            y = top + (box_height - block) / 2
            for line in lines:
                x, anchor = (width // 2, "mm") if settings["align"] == "centre" else (MARGIN, "lm")
                draw.text((x, y + size * LINE_SPACING / 2), line, font=font, fill=BLACK, anchor=anchor)
                y += size * LINE_SPACING
        return image


def create_plugin() -> Plugin:
    return BoardPlugin()
