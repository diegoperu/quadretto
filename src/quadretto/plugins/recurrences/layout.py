"""Le grafiche delle ricorrenze: forme semplici, solo colori puri del pannello, nessuna immagine esterna.

Ogni funzione riceve quanti giorni mancano (0 = è il giorno della festa). A parità di dati l'immagine è identica,
così il pannello non viene ridisegnato senza motivo.
"""

from __future__ import annotations

import datetime as dt
import math
import random

from PIL import Image, ImageDraw

from quadretto.core.dates import day_month, long_date
from quadretto.core.imaging import BLACK, BLUE, GREEN, ORANGE, RED, WHITE, YELLOW
from quadretto.core.text import draw_centered, new_canvas

Colour = tuple[int, int, int]

# Le grafiche con un disegno lo tengono a sinistra e scrivono in questa colonna.
COLUMN_X = 560
COLUMN_WIDTH = 440
OUTLINE = 4
_MARGIN = 20


def _days_word(days: int) -> str:
    return "giorno" if days == 1 else "giorni"


def _column(draw: ImageDraw.ImageDraw, y: int, text: str, size: int, fill: Colour = BLACK, bold: bool = False) -> None:
    draw_centered(draw, (COLUMN_X, y), text, size, fill, COLUMN_WIDTH, bold)


def _column_countdown(
    draw: ImageDraw.ImageDraw, title: str, days: int, footer: str, accent: Colour, ink: Colour = BLACK
) -> None:
    _column(draw, 70, title, 68, ink, bold=True)
    _column(draw, 228, str(days), 210, accent, bold=True)
    _column(draw, 365, _days_word(days), 52, ink)
    _column(draw, 430, footer, 36, ink)


def _star(draw: ImageDraw.ImageDraw, cx: int, cy: int, radius: int) -> None:
    points = []
    for step in range(10):
        reach = radius if step % 2 == 0 else radius * 0.45
        angle = -math.pi / 2 + step * math.pi / 5
        points.append((round(cx + reach * math.cos(angle)), round(cy + reach * math.sin(angle))))
    draw.polygon(points, fill=YELLOW, outline=BLACK, width=3)


def _snowflake(draw: ImageDraw.ImageDraw, cx: int, cy: int, radius: int) -> None:
    for step in range(3):
        angle = step * math.pi / 3 + math.pi / 2
        dx, dy = radius * math.cos(angle), radius * math.sin(angle)
        draw.line((cx - dx, cy - dy, cx + dx, cy + dy), fill=BLUE, width=4)


def _christmas_tree(draw: ImageDraw.ImageDraw) -> None:
    draw.rectangle((157, 385, 203, 440), fill=ORANGE, outline=BLACK, width=OUTLINE)
    # Dal basso verso l'alto: ogni palco copre la punta di quello sotto.
    for top, bottom, half in ((205, 395, 155), (130, 300, 125), (65, 205, 92)):
        draw.polygon(((180, top), (180 + half, bottom), (180 - half, bottom)), fill=GREEN, outline=BLACK,
                     width=OUTLINE)
    for cx, cy, colour in (
        (163, 150, RED), (205, 185, YELLOW), (133, 245, YELLOW), (192, 262, RED), (238, 275, ORANGE),
        (92, 355, RED), (158, 335, ORANGE), (214, 362, YELLOW), (276, 350, RED),
    ):
        draw.ellipse((cx - 14, cy - 14, cx + 14, cy + 14), fill=colour, outline=BLACK, width=3)
    _star(draw, 180, 60, 40)


def christmas(size: tuple[int, int], target: dt.date, days: int) -> Image.Image:
    image, draw = new_canvas(size)
    _christmas_tree(draw)
    for cx, cy, radius in (
        (55, 60, 16), (45, 190, 11), (300, 90, 13), (318, 215, 17), (36, 450, 10), (336, 445, 12),
        (772, 40, 14), (778, 190, 10), (330, 30, 9), (778, 400, 14), (322, 312, 11),
    ):
        _snowflake(draw, cx, cy, radius)
    if days == 0:
        _column(draw, 160, "Buon", 120, GREEN, bold=True)
        _column(draw, 290, "Natale!", 128, RED, bold=True)
        _column(draw, 420, day_month(target), 36)
    else:
        _column_countdown(draw, "Natale", days, day_month(target), RED)
    return image


def _firework(draw: ImageDraw.ImageDraw, cx: int, cy: int, radius: int, colour: Colour) -> None:
    for step in range(14):
        angle = step * math.tau / 14
        reach = radius if step % 2 == 0 else radius * 0.7
        cos, sin = math.cos(angle), math.sin(angle)
        draw.line((cx + cos * reach * 0.3, cy + sin * reach * 0.3, cx + cos * reach * 0.82, cy + sin * reach * 0.82),
                  fill=colour, width=5)
        tip_x, tip_y = cx + cos * reach, cy + sin * reach
        draw.ellipse((tip_x - 4, tip_y - 4, tip_x + 4, tip_y + 4), fill=colour)


def new_year(size: tuple[int, int], target: dt.date, days: int) -> Image.Image:
    """Cielo notturno: l'unica schermata a fondo nero."""
    image, draw = new_canvas(size)
    draw.rectangle((0, 0, *size), fill=BLACK)
    if days == 0:
        for firework in (
            (115, 110, 90, RED), (690, 100, 80, GREEN), (70, 390, 60, YELLOW), (728, 392, 68, ORANGE),
            (275, 65, 44, WHITE), (540, 430, 42, RED), (265, 425, 34, GREEN), (530, 55, 36, YELLOW),
        ):
            _firework(draw, *firework)
        width = size[0]
        draw_centered(draw, (width // 2, 155), "Buon", 100, WHITE, 420, bold=True)
        draw_centered(draw, (width // 2, 295), f"{target.year}!", 200, YELLOW, 520, bold=True)
    else:
        for firework in (
            (180, 150, 118, RED), (95, 335, 68, YELLOW), (262, 350, 80, GREEN), (320, 80, 46, ORANGE),
            (62, 62, 36, WHITE),
        ):
            _firework(draw, *firework)
        _column_countdown(draw, "Capodanno", days, long_date(target), YELLOW, ink=WHITE)
    return image


def _cake(draw: ImageDraw.ImageDraw) -> None:
    draw.ellipse((25, 390, 335, 440), fill=BLUE, outline=BLACK, width=OUTLINE)
    for left, top, right, bottom, sponge in ((50, 290, 310, 415, YELLOW), (90, 200, 270, 290, ORANGE)):
        draw.rounded_rectangle((left, top, right, bottom), radius=16, fill=sponge, outline=BLACK, width=OUTLINE)
        # Glassa che cola: una fascia con tante gocce tonde.
        drops = 6 if right - left > 200 else 4
        step = (right - left - 8) / drops
        for index in range(drops):
            x = left + 4 + index * step
            draw.ellipse((x, top + 14, x + step, top + 14 + step * 0.8), fill=RED)
        draw.rounded_rectangle((left + 4, top + 4, right - 4, top + 14 + step * 0.4), radius=8, fill=RED)
    for x, colour in ((125, BLUE), (180, GREEN), (235, BLUE)):
        draw.rectangle((x - 9, 132, x + 9, 200), fill=colour, outline=BLACK, width=3)
        draw.polygon(((x, 84), (x + 14, 112), (x, 128), (x - 14, 112)), fill=YELLOW, outline=ORANGE, width=4)


def _confetti(draw: ImageDraw.ImageDraw) -> None:
    """Sempre nello stesso posto (seme fisso), lungo i bordi per non disturbare il testo."""
    rng = random.Random(7)
    areas = ((8, 8, 320, 70), (360, 6, 790, 18), (8, 90, 30, 370), (322, 90, 332, 440), (786, 50, 794, 470),
             (360, 456, 780, 474), (20, 456, 330, 474))
    for left, top, right, bottom in areas:
        for _ in range(max(3, (right - left) * (bottom - top) // 2600)):
            x, y = rng.randint(left, right), rng.randint(top, bottom)
            colour = rng.choice((RED, BLUE, GREEN, ORANGE, YELLOW))
            angle = rng.random() * math.pi
            dx, dy = 8 * math.cos(angle), 8 * math.sin(angle)
            draw.line((x - dx, y - dy, x + dx, y + dy), fill=colour, width=6)


def birthday(size: tuple[int, int], name: str, target: dt.date, days: int, age: int | None) -> Image.Image:
    image, draw = new_canvas(size)
    _cake(draw)
    _confetti(draw)
    years = None if age is None else f"{age} {'anno' if age == 1 else 'anni'}"
    if days == 0:
        _column(draw, 100, "Tanti auguri,", 64, BLUE, bold=True)
        _column(draw, 220, f"{name}!", 130, RED, bold=True)
        if years:
            _column(draw, 350, f"Oggi compie {years}", 48)
        _column(draw, 420, day_month(target), 36)
    else:
        _column(draw, 68, name, 80, RED, bold=True)
        _column(draw, 140, f"compie {years} tra" if years else "compleanno tra", 40)
        _column(draw, 260, str(days), 180, BLUE, bold=True)
        _column(draw, 375, _days_word(days), 48)
        _column(draw, 430, day_month(target), 36)
    return image


def other(size: tuple[int, int], title: str, target: dt.date, days: int) -> Image.Image:
    """La grafica standard, la stessa impostazione del conto alla rovescia."""
    image, draw = new_canvas(size)
    width, height = size
    centre, usable = width // 2, width - 2 * _MARGIN
    draw_centered(draw, (centre, 70), title, 64, BLACK, usable, bold=True)
    if days == 0:
        draw_centered(draw, (centre, height // 2 + 10), "È oggi!", 150, BLUE, usable, bold=True)
    else:
        draw_centered(draw, (centre, 225), str(days), 210, BLUE, usable, bold=True)
        draw_centered(draw, (centre, 365), _days_word(days), 52, BLACK, usable)
    draw_centered(draw, (centre, height - 40), day_month(target), 34, BLACK, usable)
    return image
