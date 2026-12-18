"""Date scritte in italiano, senza dipendere dalle impostazioni internazionali del sistema."""

from __future__ import annotations

import datetime as dt

MONTHS = (
    "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
    "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
)


def day_month(day: dt.date) -> str:
    number = "1°" if day.day == 1 else str(day.day)
    return f"{number} {MONTHS[day.month - 1]}"


def long_date(day: dt.date) -> str:
    return f"{day_month(day)} {day.year}"


WEEKDAYS = ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica")


def weekday_name(day: dt.date) -> str:
    return WEEKDAYS[day.weekday()]
