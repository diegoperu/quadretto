"""Cosa c'è sul quadretto, quando cambia, cosa viene dopo; richiesta di "aggiorna ora".

Il web non comanda il pannello: scrive un file di richiesta; un'unità systemd `.path` avvia il renderer, che la
consuma e applica comunque la regola dei 180 s.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import islice
from pathlib import Path

from ..core.config import Config, PlaylistItem
from ..core.jsonfile import write_atomic
from ..core.paths import REFRESH_REQUEST_FILE
from ..core.registry import PluginRegistry
from ..core.schedule import (
    MIN_REFRESH_GAP,
    has_night_pause,
    in_night_pause,
    pause_end_after,
    rotation_after,
    wake_item,
)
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


def _change_after(config: Config, shown_at: datetime, item: PlaylistItem) -> datetime:
    """Quando dovrebbe cambiare un elemento andato in onda a `shown_at`."""
    due = shown_at + timedelta(minutes=item.duration_minutes)
    if wake_item(config):
        # Alla fine della pausa subentra l'elemento del risveglio, anche se la durata non è finita.
        due = min(due, pause_end_after(config.night_pause, shown_at))
    if in_night_pause(config.night_pause, due.time()):
        return pause_end_after(config.night_pause, due)
    return due


def next_change(config: Config, state: State, now: datetime) -> datetime:
    """Momento previsto del prossimo cambio (il timer scatta ogni 5 minuti: può arrivare poco dopo). Senza un
    elemento attivo in onda, il renderer provvede subito o alla fine della pausa."""
    current = _on_air(config, state)
    due = now
    if current is not None and state.shown_at is not None:
        due = max(_change_after(config, state.shown_at, current), now)
    if in_night_pause(config.night_pause, due.time()):
        return pause_end_after(config.night_pause, due)
    return due


def _on_air(config: Config, state: State) -> PlaylistItem | None:
    """L'elemento sul pannello, se è ancora nella playlist e attivo."""
    return next((item for item in config.items if item.enabled and item.id == state.current_item), None)


def _projection(config: Config, state: State, now: datetime) -> Iterator[tuple[PlaylistItem, datetime, datetime]]:
    """I prossimi cambi: (elemento, inizio, fine). Niente se non ci sono elementi attivi."""
    if not any(item.enabled for item in config.items):
        return
    wake = wake_item(config)
    previous, moment, last_id = state.shown_at or now, next_change(config, state, now), state.current_item
    while True:
        woken = wake is not None and pause_end_after(config.night_pause, previous) <= moment
        item = wake if woken else rotation_after(config, last_id)[0]
        end = _change_after(config, moment, item)
        yield item, moment, end
        previous, moment, last_id = moment, end, item.id


# Più dei cambi che stanno in due giorni con la durata minima.
MAX_PROJECTED_CHANGES = 200


def _upcoming(config: Config, state: State, registry: PluginRegistry, now: datetime) -> tuple[Entry, ...]:
    """Ogni elemento una volta, nell'ordine in cui andrà in onda, con l'ora prevista."""
    others = [item for item in rotation_after(config, state.current_item) if item.id != state.current_item]
    waiting = {item.id for item in others}
    wake = wake_item(config)
    timed: dict[str, Entry] = {}
    for item, start, _ in islice(_projection(config, state, now), MAX_PROJECTED_CHANGES):
        woken = wake is not None and item.id == wake.id
        if item.id not in timed and (item.id != state.current_item or woken):
            entry = _entry(item, registry)
            timed[item.id] = Entry(entry.item, entry.name, start)
            waiting.discard(item.id)
        if not waiting:
            break
    # Se il risveglio ricomincia il giro prima di arrivare in fondo, gli ultimi restano senza orario.
    return (*timed.values(), *(_entry(item, registry) for item in others if item.id in waiting))


def _pause_label(config: Config) -> str | None:
    pause = config.night_pause
    return f"{pause.start}–{pause.end}" if has_night_pause(pause) else None


def build_status(
    config: Config, state: State, data_dir: Path, registry: PluginRegistry, now: datetime
) -> NowStatus:
    current_item = next((item for item in config.items if item.id == state.current_item), None)
    available = state.refreshed_at + MIN_REFRESH_GAP if state.refreshed_at else None
    change = next_change(config, state, now) if current_item and state.shown_at else None
    return NowStatus(
        current=_entry(current_item, registry) if current_item else None,
        shown_at=state.shown_at,
        next_change=change,
        paused=in_night_pause(config.night_pause, now.time()),
        refreshed_at=state.refreshed_at,
        last_error=state.last_error,
        request_pending=(data_dir / REFRESH_REQUEST_FILE).exists(),
        refresh_available_at=available if available and available > now else None,
        upcoming=_upcoming(config, state, registry, now),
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
                 # I cinque colori sono finiti: ricorrenze, frase del giorno e calendario riusano quello del parente più vicino
                 # (conto alla rovescia, lavagna, data di oggi).
                 "recurrences": "red", "sun_moon": "yellow", "quotes": "green", "calendar": "orange"}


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
    kind: str  # "item" | "night"
    plugin: str | None = None


@dataclass(frozen=True)
class Ribbon:
    segments: tuple[Segment, ...]
    now: float
    plugins: tuple[str, ...]  # moduli presenti nel nastro, per la legenda


def _percent(minutes: float) -> float:
    return round(min(max(minutes, 0), MINUTES_PER_DAY) / MINUTES_PER_DAY * 100, 3)


def _segment(start_min: float, end_min: float, kind: str, plugin: str | None = None) -> Segment | None:
    start, end = _percent(start_min), _percent(end_min)
    return Segment(start, round(end - start, 3), kind, plugin) if end - start >= 0.1 else None


def _night_spans(config: Config) -> list[tuple[int, int]]:
    pause = config.night_pause
    if not has_night_pause(pause):
        return []
    start = int(pause.start[:2]) * 60 + int(pause.start[3:])
    end = int(pause.end[:2]) * 60 + int(pause.end[3:])
    return [(start, end)] if start < end else [(0, end), (start, MINUTES_PER_DAY)]


def day_ribbon(config: Config, state: State, now: datetime) -> Ribbon:
    """Il giorno di `now` in un nastro: ciò che è andato in onda, ciò che c'è, ciò che verrà e la pausa notturna.

    Il futuro è una proiezione: il renderer scatta ogni 5 minuti, quindi i cambi reali possono arrivare qualche
    minuto dopo.
    """
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def minutes(moment: datetime) -> float:
        return (moment - midnight).total_seconds() / 60

    segments: list[Segment] = []

    def add(segment: Segment | None) -> None:
        if segment:
            segments.append(segment)

    # Passato: il pannello tiene un'immagine finché non arriva la successiva.
    current = _on_air(config, state)
    boundary = state.shown_at if current and state.shown_at else now
    past = [entry for entry in state.history if entry.at < boundary]
    ends = [entry.at for entry in past[1:]] + [boundary]
    for entry, end in zip(past, ends):
        add(_segment(minutes(entry.at), minutes(end), "item", entry.plugin))

    if current is not None and state.shown_at is not None:
        add(_segment(minutes(state.shown_at), minutes(next_change(config, state, now)), "item", current.plugin))
    for item, start, stop in islice(_projection(config, state, now), MAX_PROJECTED_CHANGES):
        if minutes(start) >= MINUTES_PER_DAY:
            break
        # La durata può finire nella pausa (coperta dalla fascia notturna) o essere interrotta dal risveglio.
        shown_until = min(start + timedelta(minutes=item.duration_minutes), stop)
        add(_segment(minutes(start), minutes(shown_until), "item", item.plugin))

    for start, end in _night_spans(config):
        add(_segment(start, end, "night"))
    plugins = tuple(dict.fromkeys(segment.plugin for segment in segments if segment.plugin))
    return Ribbon(tuple(segments), _percent(minutes(now)), plugins)
