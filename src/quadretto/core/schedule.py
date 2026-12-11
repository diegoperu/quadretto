"""Decide se è il momento di aggiornare il pannello e con quale elemento. Funzioni pure, senza I/O.

Limiti del pannello (indicazioni del produttore): almeno 180 s tra due aggiornamenti, almeno uno ogni 24 ore.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from .config import Config, NightPause, PlaylistItem
from .state import State

MIN_REFRESH_GAP = timedelta(seconds=180)
# Un'ora di margine sulle 24 ore, perché il timer scatta a intervalli.
MAX_REFRESH_GAP = timedelta(hours=23)
# Evita di perdere un giro quando il timer scatta pochi secondi prima della scadenza.
TICK_TOLERANCE = timedelta(seconds=30)


@dataclass(frozen=True)
class Decision:
    refresh: bool
    reason: str
    candidates: tuple[PlaylistItem, ...] = ()
    # Vero se il pannello va ridisegnato anche con un'immagine identica alla precedente.
    must_refresh: bool = False


def in_night_pause(pause: NightPause, moment: time) -> bool:
    """La finestra può attraversare la mezzanotte; inizio uguale a fine significa nessuna pausa."""
    if not pause.enabled or pause.start == pause.end:
        return False
    start, end = time.fromisoformat(pause.start), time.fromisoformat(pause.end)
    if start < end:
        return start <= moment < end
    return moment >= start or moment < end


def _elapsed(since: datetime | None, now: datetime) -> timedelta | None:
    """None se il momento è ignoto o l'orologio è tornato molto indietro (il Pi non ha un orologio a batteria)."""
    if since is None:
        return None
    delta = now - since
    if delta < -MIN_REFRESH_GAP:
        return None
    return max(delta, timedelta(0))


def _candidates(
    config: Config, current_id: str | None, rng: random.Random, advance: bool
) -> tuple[PlaylistItem, ...]:
    """Elementi da provare in ordine: se uno non produce nulla si passa al successivo."""
    ordered = list(config.items)
    position = next((n for n, item in enumerate(ordered) if item.id == current_id), None)
    if position is not None:
        ordered = ordered[position + 1:] + ordered[:position + 1]
    others = [item for item in ordered if item.enabled and item.id != current_id]
    current = [item for item in ordered if item.enabled and item.id == current_id]
    if config.order == "random":
        rng.shuffle(others)
    return tuple(others + current) if advance else tuple(current + others)


def decide(
    config: Config, state: State, now: datetime, rng: random.Random, force: bool = False
) -> Decision:
    """`now` è l'ora locale con fuso. `force` (richiesta manuale) ignora scadenza e pausa, non i 180 s."""
    enabled = [item for item in config.items if item.enabled]
    if not enabled:
        return Decision(False, "playlist vuota")

    since_refresh = _elapsed(state.refreshed_at, now)
    if since_refresh is not None and since_refresh < MIN_REFRESH_GAP:
        return Decision(False, "intervallo minimo del pannello (180 s)")
    overdue = since_refresh is None or since_refresh >= MAX_REFRESH_GAP

    current = next((item for item in enabled if item.id == state.current_item), None)
    shown = _elapsed(state.shown_at, now)
    expired = (
        current is None
        or shown is None
        or shown >= timedelta(minutes=current.duration_minutes) - TICK_TOLERANCE
    )
    paused = in_night_pause(config.night_pause, now.time())

    if not force and not overdue:
        if paused:
            return Decision(False, "pausa notturna")
        if not expired:
            return Decision(False, "l'elemento corrente non è ancora scaduto")

    advance = force or (expired and not paused)
    return Decision(
        True,
        "richiesta manuale" if force else "aggiornamento previsto",
        candidates=_candidates(config, state.current_item, rng, advance),
        must_refresh=force or overdue,
    )
