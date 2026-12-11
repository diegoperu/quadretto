"""Icone del meteo disegnate con forme semplici, solo nei colori puri del pannello e senza sfumature (D34).

Ogni forma piena ha un bordo: la si disegna come maschera, la si allarga per il bordo e si incollano i due colori.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from enum import Enum

from PIL import Image, ImageDraw, ImageFilter

from quadretto.core.imaging import BLACK, BLUE, ORANGE, WHITE, YELLOW

Colour = tuple[int, int, int]


class Sky(Enum):
    CLEAR = "clear"
    FEW_CLOUDS = "few_clouds"
    PARTLY = "partly"
    OVERCAST = "overcast"
    FOG = "fog"
    DRIZZLE = "drizzle"
    RAIN = "rain"
    SHOWERS = "showers"
    SNOW = "snow"
    THUNDER = "thunder"


# Codici WMO usati da Open-Meteo: descrizione in italiano e icona. Un codice sconosciuto diventa "variabile".
_CODES: dict[int, tuple[str, Sky]] = {
    0: ("Sereno", Sky.CLEAR),
    1: ("Quasi sereno", Sky.FEW_CLOUDS),
    2: ("Poco nuvoloso", Sky.PARTLY),
    3: ("Coperto", Sky.OVERCAST),
    45: ("Nebbia", Sky.FOG),
    48: ("Nebbia e brina", Sky.FOG),
    51: ("Pioviggine debole", Sky.DRIZZLE),
    53: ("Pioviggine", Sky.DRIZZLE),
    55: ("Pioviggine fitta", Sky.DRIZZLE),
    56: ("Pioviggine gelata", Sky.DRIZZLE),
    57: ("Pioviggine gelata", Sky.DRIZZLE),
    61: ("Pioggia debole", Sky.RAIN),
    63: ("Pioggia", Sky.RAIN),
    65: ("Pioggia forte", Sky.RAIN),
    66: ("Pioggia gelata", Sky.RAIN),
    67: ("Pioggia gelata", Sky.RAIN),
    71: ("Neve debole", Sky.SNOW),
    73: ("Neve", Sky.SNOW),
    75: ("Neve forte", Sky.SNOW),
    77: ("Nevischio", Sky.SNOW),
    80: ("Rovesci deboli", Sky.SHOWERS),
    81: ("Rovesci", Sky.SHOWERS),
    82: ("Rovesci violenti", Sky.SHOWERS),
    85: ("Rovesci di neve", Sky.SNOW),
    86: ("Forti nevicate", Sky.SNOW),
    95: ("Temporale", Sky.THUNDER),
    96: ("Temporale e grandine", Sky.THUNDER),
    99: ("Temporale e grandine", Sky.THUNDER),
}
_UNKNOWN = ("Variabile", Sky.PARTLY)


def describe(code: int) -> tuple[str, Sky]:
    return _CODES.get(code, _UNKNOWN)


class _Tile:
    """Un quadrato di lato `size` su cui si disegna in coordinate da 0 a 1."""

    def __init__(self, size: int) -> None:
        self.size = size
        self.image = Image.new("RGB", (size, size), WHITE)
        self.draw = ImageDraw.Draw(self.image)
        self.stroke = max(2, round(size * 0.035))

    def px(self, value: float) -> int:
        return round(value * self.size)

    def box(self, cx: float, cy: float, r: float) -> tuple[int, int, int, int]:
        return (self.px(cx - r), self.px(cy - r), self.px(cx + r), self.px(cy + r))

    def filled(self, shape: Callable[[ImageDraw.ImageDraw], None], fill: Colour, outline: Colour) -> None:
        mask = Image.new("L", self.image.size, 0)
        shape(ImageDraw.Draw(mask))
        border = mask.filter(ImageFilter.MaxFilter(2 * self.stroke + 1))
        self.image.paste(outline, (0, 0), border)
        self.image.paste(fill, (0, 0), mask)


def _sun(tile: _Tile, cx: float, cy: float, r: float) -> None:
    width = tile.stroke + 1
    for step in range(8):
        angle = step * math.pi / 4
        inner, outer = r * 1.35, r * 1.75
        tile.draw.line(
            (
                tile.px(cx + inner * math.cos(angle)),
                tile.px(cy + inner * math.sin(angle)),
                tile.px(cx + outer * math.cos(angle)),
                tile.px(cy + outer * math.sin(angle)),
            ),
            fill=ORANGE,
            width=width,
        )
    tile.filled(lambda d: d.ellipse(tile.box(cx, cy, r), fill=255), YELLOW, ORANGE)


def _moon(tile: _Tile, cx: float, cy: float, r: float) -> None:
    def crescent(d: ImageDraw.ImageDraw) -> None:
        d.ellipse(tile.box(cx, cy, r), fill=255)
        d.ellipse(tile.box(cx + r * 0.55, cy - r * 0.4, r * 0.85), fill=0)

    tile.filled(crescent, YELLOW, ORANGE)


def _cloud(tile: _Tile, cx: float, cy: float, w: float, fill: Colour = WHITE) -> None:
    def shape(d: ImageDraw.ImageDraw) -> None:
        d.ellipse(tile.box(cx - w * 0.26, cy + w * 0.04, w * 0.19), fill=255)
        d.ellipse(tile.box(cx - w * 0.02, cy - w * 0.08, w * 0.26), fill=255)
        d.ellipse(tile.box(cx + w * 0.25, cy + w * 0.05, w * 0.18), fill=255)
        d.rounded_rectangle(
            (tile.px(cx - w * 0.45), tile.px(cy + w * 0.02), tile.px(cx + w * 0.43), tile.px(cy + w * 0.23)),
            radius=tile.px(w * 0.1),
            fill=255,
        )

    tile.filled(shape, fill, BLACK)


def _drops(tile: _Tile, y: float, count: int, length: float) -> None:
    width = tile.stroke + 2
    for index in range(count):
        x = 0.5 + (index - (count - 1) / 2) * 0.16
        tile.draw.line(
            (tile.px(x + 0.03), tile.px(y), tile.px(x - 0.03), tile.px(y + length)), fill=BLUE, width=width
        )


def _flakes(tile: _Tile, y: float) -> None:
    r = 0.075
    for index, x in enumerate((0.28, 0.5, 0.72)):
        cy = y + (0.07 if index == 1 else 0)
        for step in range(3):
            angle = step * math.pi / 3 + math.pi / 2
            dx, dy = r * math.cos(angle), r * math.sin(angle)
            tile.draw.line(
                (tile.px(x - dx), tile.px(cy - dy), tile.px(x + dx), tile.px(cy + dy)), fill=BLUE, width=tile.stroke + 1
            )


def _bolt(tile: _Tile) -> None:
    points = [(0.52, 0.6), (0.4, 0.8), (0.5, 0.8), (0.44, 0.97), (0.64, 0.74), (0.53, 0.74), (0.6, 0.6)]
    tile.filled(lambda d: d.polygon([(tile.px(x), tile.px(y)) for x, y in points], fill=255), YELLOW, BLACK)


def _fog(tile: _Tile) -> None:
    height = max(3, tile.px(0.06))
    for index, (left, right) in enumerate(((0.18, 0.82), (0.1, 0.72), (0.26, 0.9), (0.16, 0.78))):
        top = tile.px(0.25 + index * 0.15)
        tile.draw.rounded_rectangle(
            (tile.px(left), top, tile.px(right), top + height),
            radius=height // 2,
            fill=BLACK if index % 2 == 0 else BLUE,
        )


def _light(tile: _Tile, night: bool, cx: float, cy: float, r: float) -> None:
    (_moon if night else _sun)(tile, cx, cy, r)


def draw_icon(sky: Sky, size: int, night: bool = False) -> Image.Image:
    tile = _Tile(size)
    if sky is Sky.CLEAR:
        _light(tile, night, 0.5, 0.5, 0.26)
    elif sky is Sky.FEW_CLOUDS:
        _light(tile, night, 0.42, 0.4, 0.22)
        _cloud(tile, 0.63, 0.68, 0.55)
    elif sky is Sky.PARTLY:
        _light(tile, night, 0.34, 0.33, 0.21)
        _cloud(tile, 0.6, 0.66, 0.72)
    elif sky is Sky.OVERCAST:
        _cloud(tile, 0.62, 0.38, 0.6)
        _cloud(tile, 0.45, 0.58, 0.82)
    elif sky is Sky.FOG:
        _fog(tile)
    elif sky is Sky.SHOWERS:
        _light(tile, night, 0.3, 0.3, 0.16)
        _cloud(tile, 0.6, 0.48, 0.72)
        _drops(tile, 0.74, 3, 0.16)
    else:
        _cloud(tile, 0.5, 0.36, 0.86)
        if sky is Sky.DRIZZLE:
            _drops(tile, 0.72, 3, 0.08)
        elif sky is Sky.RAIN:
            _drops(tile, 0.68, 4, 0.2)
        elif sky is Sky.SNOW:
            _flakes(tile, 0.7)
        elif sky is Sky.THUNDER:
            _bolt(tile)
    return tile.image
