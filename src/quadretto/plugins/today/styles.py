"""Le quattro grafiche della data di oggi. Ognuna disegna su una tela 800x480 con i colori puri del pannello."""

from __future__ import annotations

import calendar
import datetime as dt
from collections.abc import Callable

from PIL import ImageDraw

from quadretto.core.imaging import BLACK, RED, WHITE
from quadretto.core.text import draw_fitted

from .calendar_names import MONTHS, WEEKDAY_INITIALS, WEEKDAYS

Colour = tuple[int, int, int]
Style = Callable[[ImageDraw.ImageDraw, tuple[int, int], dt.date, Colour], None]
MARGIN = 40


def _month_title(day: dt.date) -> str:
    return f"{MONTHS[day.month - 1]} {day.year}"


def page(draw: ImageDraw.ImageDraw, size: tuple[int, int], day: dt.date, accent: Colour) -> None:
    """Foglio di calendario a strappo: fascia con il mese, giorno enorme, giorno della settimana."""
    width, height = size
    usable = width - 2 * MARGIN
    draw.rectangle((0, 0, width - 1, height - 1), outline=BLACK, width=6)
    draw.rectangle((3, 3, width - 4, 140), fill=accent)
    for x in (width // 4, 3 * width // 4):
        draw.ellipse((x - 14, 22, x + 14, 50), fill=WHITE, outline=BLACK, width=3)
    draw_fitted(draw, (width // 2, 100), _month_title(day).capitalize(), 64, WHITE, usable, bold=True)
    draw_fitted(draw, (width // 2, 285), str(day.day), 220, BLACK, usable, bold=True)
    draw_fitted(draw, (width // 2, 425), WEEKDAYS[day.weekday()], 64, accent, usable, bold=True)


def big(draw: ImageDraw.ImageDraw, size: tuple[int, int], day: dt.date, accent: Colour) -> None:
    """Il numero del giorno gigante a sinistra, il resto in colonna a destra."""
    width, height = size
    draw_fitted(draw, (MARGIN, height // 2 - 10), str(day.day), 340, accent, 400, bold=True, anchor="lm")
    column = 470
    usable = width - column - MARGIN
    draw.line((column - 25, 90, column - 25, height - 90), fill=BLACK, width=4)
    draw_fitted(draw, (column, 170), WEEKDAYS[day.weekday()], 64, BLACK, usable, bold=True, anchor="lm")
    draw_fitted(draw, (column, 250), MONTHS[day.month - 1], 56, BLACK, usable, anchor="lm")
    draw_fitted(draw, (column, 320), str(day.year), 48, accent, usable, bold=True, anchor="lm")


def month(draw: ImageDraw.ImageDraw, size: tuple[int, int], day: dt.date, accent: Colour) -> None:
    """Il mese intero (lunedì per primo) con oggi evidenziato e le domeniche in rosso."""
    width, _ = size
    grid_width = width - 2 * MARGIN
    column = grid_width / 7
    draw_fitted(draw, (width // 2, 44), _month_title(day).capitalize(), 56, accent, grid_width, bold=True)
    for index, initial in enumerate(WEEKDAY_INITIALS):
        colour = RED if index == 6 else BLACK
        draw_fitted(draw, (round(MARGIN + column * (index + 0.5)), 108), initial, 28, colour, 60, bold=True)
    draw.line((MARGIN, 130, width - MARGIN, 130), fill=BLACK, width=3)
    for row, week in enumerate(calendar.Calendar(firstweekday=0).monthdayscalendar(day.year, day.month)):
        y = 164 + row * 52
        for index, number in enumerate(week):
            if number == 0:
                continue
            x = round(MARGIN + column * (index + 0.5))
            if number == day.day:
                draw.ellipse((x - 25, y - 25, x + 25, y + 25), fill=accent)
                draw_fitted(draw, (x, y), str(number), 34, WHITE, 52, bold=True)
            else:
                draw_fitted(draw, (x, y), str(number), 34, RED if index == 6 else BLACK, 52)


def text(draw: ImageDraw.ImageDraw, size: tuple[int, int], day: dt.date, accent: Colour) -> None:
    """Data per esteso con settimana, giorno dell'anno e barra di avanzamento dell'anno."""
    width, height = size
    usable = width - 2 * MARGIN
    year_days = 366 if calendar.isleap(day.year) else 365
    ordinal = day.timetuple().tm_yday
    draw_fitted(draw, (width // 2, 85), WEEKDAYS[day.weekday()], 92, accent, usable, bold=True)
    draw_fitted(draw, (width // 2, 215), f"{day.day} {MONTHS[day.month - 1]}", 124, BLACK, usable, bold=True)
    draw_fitted(draw, (width // 2, 317), str(day.year), 64, BLACK, usable)
    left, right, top = MARGIN + 20, width - MARGIN - 20, 398
    draw.rectangle((left, top, right, top + 22), outline=BLACK, width=3)
    draw.rectangle((left, top, left + round((right - left) * ordinal / year_days), top + 22), fill=accent)
    week = day.isocalendar().week
    draw_fitted(draw, (width // 2, 445), f"Settimana {week} · giorno {ordinal} di {year_days}", 28, BLACK, usable)


STYLES: dict[str, Style] = {"page": page, "big": big, "month": month, "text": text}
