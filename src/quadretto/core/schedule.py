"""Decide se è il momento di aggiornare il pannello e con quale elemento. Funzioni pure, senza I/O.

Limiti del pannello (indicazioni del produttore): almeno 180 s tra due aggiornamenti, almeno uno ogni 24 ore.
"""

from __future__ import annotations

import hashlib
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


def has_night_pause(pause: NightPause) -> bool:
    """Inizio uguale a fine significa nessuna pausa."""
    return pause.enabled and pause.start != pause.end


def in_night_pause(pause: NightPause, moment: time) -> bool:
    """La finestra può attraversare la mezzanotte."""
    if not has_night_pause(pause):
        return False
    start, end = time.fromisoformat(pause.start), time.fromisoformat(pause.end)
    if start < end:
        return start <= moment < end
    return moment >= start or moment < end


def pause_end_after(pause: NightPause, moment: datetime) -> datetime:
    """La prima fine di pausa successiva a `moment`."""
    end = time.fromisoformat(pause.end)
    candidate = moment.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    return candidate if candidate > moment else candidate + timedelta(days=1)


def wake_item(config: Config) -> PlaylistItem | None:
    """L'elemento scelto per il risveglio; None se non scelto, spento, tolto o se non c'è pausa notturna."""
    if not has_night_pause(config.night_pause):
        return None
    return next((item for item in config.items if item.enabled and item.id == config.wake_item), None)


def _wake_due(config: Config, shown_at: datetime | None, now: datetime) -> PlaylistItem | None:
    """L'elemento del risveglio, se la pausa è finita e da allora non è ancora cambiato nulla."""
    item = wake_item(config)
    if item is None or shown_at is None or in_night_pause(config.night_pause, now.time()):
        return None
    # Nel fuso di adesso: la notte del cambio dell'ora la fine della pausa non deve spostarsi.
    return item if pause_end_after(config.night_pause, shown_at.astimezone(now.tzinfo)) <= now else None


def rotation_order(config: Config) -> tuple[PlaylistItem, ...]:
    """L'ordine in cui gli elementi vanno in onda. Quello casuale dipende solo dal seme e dagli identificativi: non
    cambia tra un'esecuzione e l'altra, quindi la web può mostrare cosa verrà."""
    if config.order != "random":
        return config.items

    def rank(item: PlaylistItem) -> bytes:
        return hashlib.sha256(f"{config.shuffle_seed}/{item.id}".encode()).digest()

    return tuple(sorted(config.items, key=rank))


def rotation_after(config: Config, item_id: str | None) -> list[PlaylistItem]:
    """Elementi attivi nell'ordine di rotazione, da quello dopo `item_id` (che, se attivo, è l'ultimo)."""
    ordered = list(rotation_order(config))
    position = next((n for n, item in enumerate(ordered) if item.id == item_id), None)
    if position is not None:
        ordered = ordered[position + 1:] + ordered[:position + 1]
    return [item for item in ordered if item.enabled]


def _elapsed(since: datetime | None, now: datetime) -> timedelta | None:
    """None se il momento è ignoto o l'orologio è tornato molto indietro (il Pi non ha un orologio a batteria)."""
    if since is None:
        return None
    delta = now - since
    if delta < -MIN_REFRESH_GAP:
        return None
    return max(delta, timedelta(0))


def _candidates(config: Config, current_id: str | None, advance: bool) -> tuple[PlaylistItem, ...]:
    """Elementi da provare in ordine: se uno non produce nulla si passa al successivo."""
    ordered = rotation_after(config, current_id)
    others = [item for item in ordered if item.id != current_id]
    current = [item for item in ordered if item.id == current_id]
    return tuple(others + current) if advance else tuple(current + others)


def manual_next(config: Config, state: State, now: datetime) -> PlaylistItem | None:
    """Il primo elemento che proverebbe un «aggiorna ora» semplice adesso (per dare un nome al pulsante)."""
    wake = _wake_due(config, state.shown_at, now)
    if wake is not None:
        return wake
    return next(iter(_candidates(config, state.current_item, advance=True)), None)


def decide(
    config: Config, state: State, now: datetime, force: bool = False, requested_item: str | None = None
) -> Decision:
    """`now` è l'ora locale con fuso. `force` (richiesta manuale) ignora scadenza e pausa, non i 180 s.

    `requested_item` (solo con `force`): l'elemento chiesto dalla web va per primo, se è attivo.
    """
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
    wake = _wake_due(config, state.shown_at, now)

    requested = next((item for item in enabled if item.id == requested_item), None) if force else None
    if requested is not None:
        return Decision(
            True,
            "richiesta manuale",
            candidates=_candidates(config, requested.id, advance=False),
            must_refresh=True,
        )

    if not force and not overdue:
        if paused:
            return Decision(False, "pausa notturna")
        if not expired and wake is None:
            return Decision(False, "l'elemento corrente non è ancora scaduto")

    if wake is not None:
        # Primo per il risveglio; se non ha nulla da mostrare o fallisce, la rotazione prosegue dopo di lui.
        return Decision(
            True,
            "richiesta manuale" if force else "risveglio",
            candidates=_candidates(config, wake.id, advance=False),
            must_refresh=force or overdue,
        )
    advance = force or (expired and not paused)
    return Decision(
        True,
        "richiesta manuale" if force else "aggiornamento previsto",
        candidates=_candidates(config, state.current_item, advance),
        must_refresh=force or overdue,
    )
