"""La grafica dell'agenda: oggi in evidenza, poi i giorni successivi con ora e titolo.

Solo testo e forme, colori puri del pannello. A parità di dati l'immagine è identica.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from PIL import Image, ImageDraw

from quadretto.core.dates import MONTHS, weekday_name
from quadretto.core.imaging import BLACK, RED, WHITE
from quadretto.core.text import draw_fitted, new_canvas

Colour = tuple[int, int, int]

MARGIN = 40
HEADER_CENTRE_Y = 36
HEADER_RULE_Y = 68
BODY_TOP = 80
BODY_BOTTOM = 466
FOOTER_HEIGHT = 26
TIME_WIDTH = 150
TODAY_HEADING, TODAY_ROW, TODAY_FONT = 38, 42, 30
LATER_HEADING, LATER_ROW, LATER_FONT = 32, 34, 25
EMPTY_TODAY = "Nessun impegno"


@dataclass(frozen=True)
class AgendaRow:
    when: str  # «09:30» oppure «Tutto il giorno»
    title: str


@dataclass(frozen=True)
class AgendaDay:
    day: dt.date
    rows: tuple[AgendaRow, ...]


def day_heading(day: dt.date, today: dt.date) -> str:
    when = f"{weekday_name(day)} {day.day} {MONTHS[day.month - 1]}"
    delta = (day - today).days
    return f"{'Oggi' if delta == 0 else 'Domani'} · {when}" if delta in (0, 1) else when


def _place(days: Sequence[AgendaDay], today: dt.date, limit: int) -> tuple[list[tuple[AgendaDay, int]], int]:
    """Quali righe entrano fino a `limit`: (giorno, quante righe), e quante restano fuori."""
    placed: list[tuple[AgendaDay, int]] = []
    y, hidden = BODY_TOP, 0
    for entry in days:
        is_today = entry.day == today
        heading, row = (TODAY_HEADING, TODAY_ROW) if is_today else (LATER_HEADING, LATER_ROW)
        rows = max(1, len(entry.rows))  # oggi senza eventi ha comunque una riga
        fits = 0
        if y + heading + row <= limit:
            fits = min(rows, (limit - y - heading) // row)
        if fits:
            placed.append((entry, min(fits, len(entry.rows))))
            y += heading + fits * row + 6
        hidden += len(entry.rows) - min(fits, len(entry.rows))
    return placed, hidden


def _draw_day(draw: ImageDraw.ImageDraw, y: int, entry: AgendaDay, count: int, today: dt.date, accent: Colour,
              width: int) -> int:
    is_today = entry.day == today
    heading, row, font = (TODAY_HEADING, TODAY_ROW, TODAY_FONT) if is_today else (LATER_HEADING, LATER_ROW, LATER_FONT)
    label = day_heading(entry.day, today)
    if is_today:
        draw.rectangle((MARGIN, y, width - MARGIN, y + heading - 4), fill=accent)
        draw_fitted(draw, (MARGIN + 12, y + heading // 2 - 2), label, 26, WHITE, width - 2 * MARGIN - 24, True, "lm")
    else:
        draw_fitted(draw, (MARGIN, y + heading // 2), label, 23, accent, width - 2 * MARGIN, True, "lm")
        draw.line((MARGIN, y + heading - 3, width - MARGIN, y + heading - 3), fill=accent, width=2)
    y += heading
    rows = entry.rows[:count] or (AgendaRow("", EMPTY_TODAY),)
    for item in rows:
        centre = y + row // 2
        if item.when:
            small = len(item.when) > 5
            draw_fitted(draw, (MARGIN + 12, centre), item.when, font - (6 if small else 0), BLACK, TIME_WIDTH - 12,
                        not small, "lm")
        draw_fitted(draw, (MARGIN + 12 + TIME_WIDTH if item.when else MARGIN + 12, centre), item.title, font, BLACK,
                    width - 2 * MARGIN - 12 - (TIME_WIDTH if item.when else 0), False, "lm")
        y += row
    return y + 6


def agenda(
    size: tuple[int, int],
    name: str,
    days: Sequence[AgendaDay],
    today: dt.date,
    window_days: int,
    accent: Colour,
    stale: str | None = None,
) -> Image.Image:
    """`days` contiene i giorni con eventi, in ordine; `stale` ("dati delle 09:40") compare in rosso se i dati sono vecchi."""
    image, draw = new_canvas(size)
    width = size[0]
    draw_fitted(draw, (MARGIN, HEADER_CENTRE_Y), name, 38, BLACK, width - 2 * MARGIN - (190 if stale else 0), True, "lm")
    if stale:
        draw_fitted(draw, (width - MARGIN, HEADER_CENTRE_Y), stale, 22, RED, 180, False, "rm")
    draw.line((MARGIN, HEADER_RULE_Y, width - MARGIN, HEADER_RULE_Y), fill=accent, width=4)

    shown = list(days)
    if not any(entry.day == today for entry in shown):
        shown.insert(0, AgendaDay(today, ()))
    if not any(entry.rows for entry in shown):
        draw_fitted(draw, (width // 2, 240), "Nessun impegno", 64, accent, width - 2 * MARGIN, True)
        draw_fitted(draw, (width // 2, 316), f"nei prossimi {window_days} giorni" if window_days > 1 else "oggi",
                    32, BLACK, width - 2 * MARGIN)
        return image

    placed, hidden = _place(shown, today, BODY_BOTTOM)
    if hidden:
        placed, hidden = _place(shown, today, BODY_BOTTOM - FOOTER_HEIGHT)
    y = BODY_TOP
    for entry, count in placed:
        y = _draw_day(draw, y, entry, count, today, accent, width)
    if hidden:
        more = f"… e altri {hidden} impegni" if hidden > 1 else "… e un altro impegno"
        draw_fitted(draw, (width - MARGIN, BODY_BOTTOM - FOOTER_HEIGHT // 2 + 4), more, 22, BLACK, 360, False, "rm")
    return image
