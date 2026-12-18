"""Filtri e variabili comuni dei template (orari e durate in italiano)."""

from __future__ import annotations

from datetime import datetime

from flask import Flask, request

from .forms import display_value, input_name
from .services import services
from .pictograms import pictogram
from .status import magnet_colour, magnet_family

WEEKDAYS = ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica")


def clock(value: datetime | None) -> str:
    return value.strftime("%H:%M") if value else "—"


def moment(value: datetime | None, now: datetime | None = None) -> str:
    """"14:32" oggi, "ieri 14:32", altrimenti "lunedì 8, 14:32"."""
    if value is None:
        return "mai"
    if now is not None:
        days = (now.date() - value.date()).days
        if days == 0:
            return clock(value)
        if days == 1:
            return f"ieri {clock(value)}"
        if days == -1:
            return f"domani {clock(value)}"
    return f"{WEEKDAYS[value.weekday()]} {value.day}, {clock(value)}"


def duration(minutes: int) -> str:
    hours, rest = divmod(int(minutes), 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h" if not rest else f"{hours} h {rest} min"


def uptime(seconds: int | None) -> str:
    if seconds is None:
        return "non disponibile"
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    return f"{days} g {hours} h" if days else f"{hours} h {rest // 60} min"


def decimal(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def legend(plugin_ids) -> list[tuple[str, str]]:
    """Voci della legenda del nastro: una per famiglia presente (classe del colore, nome), nell'ordine di comparsa."""
    names = services().registry.available()
    entries: dict[str, tuple[str, str]] = {}
    for plugin_id in plugin_ids:
        family = magnet_family(plugin_id)
        label = family or (names[plugin_id].name if plugin_id in names else plugin_id)
        entries.setdefault(label, ("m-" + magnet_colour(plugin_id, services().registry), label))
    return list(entries.values())


def register_filters(app: Flask) -> None:
    app.jinja_env.filters.update(clock=clock, moment=moment, duration=duration, uptime=uptime,
                                 field_value=display_value, decimal=decimal)
    app.jinja_env.globals.update(
        input_name=input_name,
        magnet=lambda plugin_id: "m-" + magnet_colour(plugin_id, services().registry),
        pictogram=pictogram,
        legend=legend,
    )

    @app.context_processor
    def theme():
        from .views_system import current_theme

        return {"theme": current_theme(), "endpoint": request.endpoint or ""}
