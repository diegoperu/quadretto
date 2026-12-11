"""Data di oggi: sceglie la grafica dalle impostazioni e disegna il giorno corrente."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PIL import Image

from quadretto.core.imaging import BLACK, BLUE, GREEN, ORANGE, RED
from quadretto.core.plugin import Plugin, RenderContext
from quadretto.core.text import new_canvas

from .styles import STYLES

_COLOURS = {"red": RED, "blue": BLUE, "green": GREEN, "orange": ORANGE, "black": BLACK}


class TodayPlugin(Plugin):
    def render(self, context: RenderContext, settings: Mapping[str, Any]) -> Image.Image:
        image, draw = new_canvas(context.size)
        STYLES[settings["style"]](draw, context.size, context.now.date(), _COLOURS[settings["colour"]])
        return image


def create_plugin() -> Plugin:
    return TodayPlugin()
