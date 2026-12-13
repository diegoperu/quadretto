"""Cosa c'è sul quadretto, quando cambia, cosa viene dopo; richiesta di "aggiorna ora".

Il web non comanda il pannello: scrive un file di richiesta; un'unità systemd `.path` avvia il renderer, che la
consuma e applica comunque la regola dei 180 s.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path

from ..core.config import Config, PlaylistItem
from ..core.jsonfile import write_atomic
from ..core.paths import REFRESH_REQUEST_FILE
from ..core.registry import PluginRegistry
from ..core.schedule import MIN_REFRESH_GAP, in_night_pause
from ..core.state import State

PREVIEW_FILE = "current.png"


@dataclass(frozen=True)
class Entry:
    item: PlaylistItem
    name: str
    # Inizio previsto (solo con l'ordine in sequenza; con l'ordine casuale non si può sapere).
    starts_at: datetime | None = None


@dataclass(frozen=True)
class NowStatus:
    current: Entry | None
    shown_at: datetime | None
    next_change: datetime | None
    paused: bool
    refreshed_at: datetime | None
    last_error: str | None
    request_pending: bool
    refresh_available_at: datetime | None
    upcoming: tuple[Entry, ...]
    random_order: bool
    has_preview: bool
    pause_label: str | None
    ribbon: "Ribbon"


def _entry(item: PlaylistItem, registry: PluginRegistry) -> Entry:
    info = registry.available().get(item.plugin)
    return Entry(item=item, name=info.name if info else item.plugin)


def _pause_end_after(config: Config, moment: datetime) -> datetime:
    end = time.fromisoformat(config.night_pause.end)
    candidate = moment.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    return candidate if candidate > moment else candidate + timedelta(days=1)


def next_change(config: Config, state: State, current: PlaylistItem | None) -> datetime | None:
    """Momento previsto del prossimo cambio (il timer scatta ogni 5 minuti: può arrivare poco dopo)."""
    if current is None or state.shown_at is None:
        return None
    due = state.shown_at + timedelta(minutes=current.duration_minutes)
    if in_night_pause(config.night_pause, due.time()):
        return _pause_end_after(config, due)
    return due


def _upcoming(
    config: Config, current_id: str | None, registry: PluginRegistry, first_change: datetime | None
) -> tuple[Entry, ...]:
    items = list(config.items)
    position = next((n for n, item in enumerate(items) if item.id == current_id), None)
    if position is not None:
        items = items[position + 1:] + items[:position]
    entries = [_entry(item, registry) for item in items if item.enabled]
    if config.order != "sequential" or first_change is None:
        return tuple(entries)
    timed, cursor = [], first_change
    for entry in entries:
        if in_night_pause(config.night_pause, cursor.time()):
            cursor = _pause_end_after(config, cursor)
        timed.append(Entry(entry.item, entry.name, cursor))
        cursor += timedelta(minutes=entry.item.duration_minutes)
    return tuple(timed)


def _pause_label(config: Config) -> str | None:
    pause = config.night_pause
    return f"{pause.start}–{pause.end}" if pause.enabled and pause.start != pause.end else None


def build_status(
    config: Config, state: State, data_dir: Path, registry: PluginRegistry, now: datetime
) -> NowStatus:
    current_item = next((item for item in config.items if item.id == state.current_item), None)
    available = state.refreshed_at + MIN_REFRESH_GAP if state.refreshed_at else None
    change = next_change(config, state, current_item)
    return NowStatus(
        current=_entry(current_item, registry) if current_item else None,
        shown_at=state.shown_at,
        next_change=change,
        paused=in_night_pause(config.night_pause, now.time()),
        refreshed_at=state.refreshed_at,
        last_error=state.last_error,
        request_pending=(data_dir / REFRESH_REQUEST_FILE).exists(),
        refresh_available_at=available if available and available > now else None,
        upcoming=_upcoming(config, state.current_item, registry, change),
        random_order=config.order == "random",
        has_preview=(data_dir / PREVIEW_FILE).is_file(),
        ribbon=day_ribbon(config, state, now),
        pause_label=_pause_label(config),
    )


def request_refresh(data_dir: Path, now: datetime) -> None:
    stamp = now.isoformat().encode("ascii")
    write_atomic(data_dir / REFRESH_REQUEST_FILE, lambda handle: handle.write(stamp))


MINUTES_PER_DAY = 24 * 60
# Colori delle calamite (classi CSS `m-<nome>`). I moduli già in uso hanno un colore fisso, così aggiungerne uno nuovo non
# cambia quelli che la famiglia conosce; gli altri prendono i colori restanti nell'ordine alfabetico dei moduli.
MAGNET_COLOURS = ("red", "blue", "yellow", "green", "orange")
FIXED_MAGNETS = {"countdown": "red", "photos": "blue", "weather": "yellow", "board": "green", "today": "orange",
                 # I cinque colori sono finiti: il rosso è quello del conto alla rovescia, il parente più vicino.
                 "recurrences": "red", "sun_moon": "yellow"}


def magnet_colour(plugin_id: str, registry: PluginRegistry) -> str:
    if plugin_id in FIXED_MAGNETS:
        return FIXED_MAGNETS[plugin_id]
    spare = [colour for colour in MAGNET_COLOURS if colour not in FIXED_MAGNETS.values()] or list(MAGNET_COLOURS)
    others = sorted(name for name in registry.available() if name not in FIXED_MAGNETS)
    position = others.index(plugin_id) if plugin_id in others else len(others)
    return spare[position % len(spare)]


@dataclass(frozen=True)
class Segment:
    start: float  # percentuale del giorno, 0-100
    width: float
    kind: str  # "item" | "unknown" | "night"
    plugin: str | None = None


@dataclass(frozen=True)
class Ribbon:
    segments: tuple[Segment, ...]
    now: float
    plugins: tuple[str, ...]  # moduli presenti nel nastro, per la legenda
    predictable: bool  # falso con l'ordine casuale: il futuro non si può disegnare


def _percent(minutes: float) -> float:
    return round(min(max(minutes, 0), MINUTES_PER_DAY) / MINUTES_PER_DAY * 100, 3)


def _segment(start_min: float, end_min: float, kind: str, plugin: str | None = None) -> Segment | None:
    start, end = _percent(start_min), _percent(end_min)
    return Segment(start, round(end - start, 3), kind, plugin) if end - start >= 0.1 else None


def _night_spans(config: Config) -> list[tuple[int, int]]:
    pause = config.night_pause
    if not pause.enabled or pause.start == pause.end:
        return []
    start = int(pause.start[:2]) * 60 + int(pause.start[3:])
    end = int(pause.end[:2]) * 60 + int(pause.end[3:])
    return [(start, end)] if start < end else [(0, end), (start, MINUTES_PER_DAY)]


def day_ribbon(config: Config, state: State, now: datetime) -> Ribbon:
    """Il giorno di `now` in un nastro: pausa notturna, elemento in onda e, con l'ordine in sequenza, i prossimi.

    È una proiezione: il renderer scatta ogni 5 minuti, quindi i cambi reali possono arrivare qualche minuto dopo.
    """
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def minutes(moment: datetime) -> float:
        return (moment - midnight).total_seconds() / 60

    items = {item.id: item for item in config.items}
    current = items.get(state.current_item) if state.current_item else None
    if current is not None and not current.enabled:
        current = None
    segments: list[Segment] = []
    night = _night_spans(config)
    predictable = config.order == "sequential"

    def add(segment: Segment | None) -> None:
        if segment:
            segments.append(segment)

    if current is not None and state.shown_at is not None:
        end = next_change(config, state, current)
        add(_segment(minutes(state.shown_at), minutes(end), "item", current.plugin))
        if predictable:
            order = [item for item in config.items if item.enabled]
            position = order.index(current)
            cycle = order[position + 1:] + order[:position + 1]
            cursor, step = minutes(end), 0
            while cursor < MINUTES_PER_DAY and step < 200:
                item = cycle[step % len(cycle)]
                step += 1
                span = next((pair for pair in night if pair[0] <= cursor < pair[1]), None)
                if span:
                    cursor = span[1]
                    continue
                stop = cursor + item.duration_minutes
                add(_segment(cursor, stop, "item", item.plugin))
                cursor = stop
                span = next((pair for pair in night if pair[0] < cursor <= pair[1]), None)
                if span:
                    cursor = span[1]
        else:
            add(_segment(minutes(end), MINUTES_PER_DAY, "unknown"))
    for start, end in night:
        add(_segment(start, end, "night"))
    plugins = tuple(dict.fromkeys(segment.plugin for segment in segments if segment.plugin))
    return Ribbon(tuple(segments), _percent(minutes(now)), plugins, predictable)
