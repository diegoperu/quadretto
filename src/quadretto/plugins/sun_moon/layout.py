"""Schermata divisa in due: a sinistra il giorno (sole, fondo bianco), a destra la notte (luna, fondo nero)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from PIL import Image, ImageDraw

from quadretto.core.imaging import BLACK, BLUE, ORANGE, RED, WHITE, YELLOW
from quadretto.core.text import draw_centered, new_canvas

HALF = 400
_SUN_X, _MOON_X = 200, 600
_COLUMN = 370
MOON_CENTRE_Y, MOON_RADIUS = 215, 122


@dataclass(frozen=True)
class SkyView:
    city: str
    # None quando il sole non sorge o non tramonta: allora `sun_note` dice quale dei due.
    sunrise: str | None
    sunset: str | None
    sun_note: str
    day_length: str
    change: str
    phase_name: str
    illumination: float
    waxing: bool
    southern: bool
    next_phase: str


def _sun(draw: ImageDraw.ImageDraw) -> None:
    """Sole a metà sull'orizzonte."""
    horizon, radius = 175, 56
    for step in range(1, 8):
        angle = math.pi + step * math.pi / 8
        cos, sin = math.cos(angle), math.sin(angle)
        draw.line((_SUN_X + cos * (radius + 14), horizon + sin * (radius + 14),
                   _SUN_X + cos * (radius + 38), horizon + sin * (radius + 38)), fill=ORANGE, width=7)
    draw.pieslice((_SUN_X - radius, horizon - radius, _SUN_X + radius, horizon + radius), 180, 360,
                  fill=YELLOW, outline=ORANGE, width=5)
    draw.line((40, horizon, HALF - 40, horizon), fill=BLACK, width=4)


def _moon(draw: ImageDraw.ImageDraw, illumination: float, waxing: bool, southern: bool) -> None:
    """Riga per riga: il confine tra luce e ombra è una mezza ellisse. La parte in ombra resta blu."""
    radius = MOON_RADIUS
    # Nell'emisfero nord la luna crescente è illuminata a destra; a sud è il contrario.
    lit_on_right = waxing != southern
    for row in range(-radius, radius + 1):
        half = math.sqrt(radius * radius - row * row)
        y = MOON_CENTRE_Y + row
        draw.line((_MOON_X - half, y, _MOON_X + half, y), fill=BLUE)
        edge = (1 - 2 * illumination) * half
        left, right = (edge, half) if lit_on_right else (-half, -edge)
        if right - left >= 1:
            draw.line((_MOON_X + left, y, _MOON_X + right, y), fill=YELLOW)
    draw.ellipse((_MOON_X - radius, MOON_CENTRE_Y - radius, _MOON_X + radius, MOON_CENTRE_Y + radius),
                 outline=WHITE, width=3)


def _stars(draw: ImageDraw.ImageDraw) -> None:
    for x, y, radius in ((432, 108, 3), (455, 320, 2), (764, 96, 2), (748, 300, 3), (440, 200, 2), (772, 205, 2),
                         (472, 130, 2), (726, 140, 2)):
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=WHITE)


def draw_sky(size: tuple[int, int], view: SkyView) -> Image.Image:
    image, draw = new_canvas(size)
    width, height = size
    draw.rectangle((HALF, 0, width, height), fill=BLACK)

    def sun_text(x: int, y: int, text: str, text_size: int, fill=BLACK, bold=False, room=_COLUMN) -> None:
        draw_centered(draw, (x, y), text, text_size, fill, room, bold)

    sun_text(_SUN_X, 40, view.city, 40, bold=True)
    _sun(draw)
    if view.sunrise is None or view.sunset is None:
        sun_text(_SUN_X, 260, view.sun_note, 36, RED, bold=True)
    else:
        for x, label, value in ((105, "Alba", view.sunrise), (295, "Tramonto", view.sunset)):
            sun_text(x, 214, label, 30, room=180)
            sun_text(x, 266, value, 62, bold=True, room=185)
    sun_text(_SUN_X, 340, "Durata del giorno", 28)
    sun_text(_SUN_X, 389, view.day_length, 52, ORANGE, bold=True)
    sun_text(_SUN_X, 444, view.change, 28)

    _stars(draw)
    draw_centered(draw, (_MOON_X, 46), view.phase_name, 40, WHITE, _COLUMN, bold=True)
    _moon(draw, view.illumination, view.waxing, view.southern)
    draw_centered(draw, (_MOON_X, 385), f"illuminata al {round(view.illumination * 100)}%", 38, WHITE, _COLUMN)
    draw_centered(draw, (_MOON_X, 440), view.next_phase, 30, YELLOW, _COLUMN)
    return image
