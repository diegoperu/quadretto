"""Un ciclo di aggiornamento: leggere, decidere, disegnare, mostrare, ricordare. Poi il processo termina."""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import random
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

from PIL import Image

from ..display.base import Display
from .config import Config, PlaylistItem, load_config
from .errors import AlreadyRunning, NothingToShow, PluginError, QuadrettoError
from .expiry import remove_expired
from .imaging import PANEL_SIZE, prepare
from .paths import plugin_data_dir
from .plugin import RenderContext
from .refresh import RefreshRequest
from .registry import PluginRegistry
from .schedule import Decision, decide
from .schema import validate_settings
from .state import State, load_state, save_state

SETTINGS_FILE = "settings.json"
STATE_FILE = "state.json"
MAX_PLUGIN_STATE_BYTES = 128 * 1024

log = logging.getLogger(__name__)


class Outcome(Enum):
    UPDATED = "aggiornato"
    UNCHANGED = "invariato"
    SKIPPED = "nessuna azione"
    FAILED = "errore"


@dataclass(frozen=True)
class RunResult:
    outcome: Outcome
    detail: str


def render_item(
    registry: PluginRegistry,
    data_dir: Path,
    item: PlaylistItem,
    config: Config,
    state: State,
    now: datetime,
    rng: random.Random,
    preview: bool = False,
    requested: str | None = None,
) -> tuple[Image.Image, dict[str, Any]]:
    """Disegna un elemento pronto per il pannello. Restituisce anche la memoria aggiornata, che il chiamante può
    salvare o ignorare (l'anteprima la ignora: non deve far avanzare la rotazione delle foto)."""
    info = registry.info(item.plugin)
    settings = validate_settings(info.fields, item.settings)
    # Copia: se il disegno fallisce, la memoria precedente resta intatta.
    plugin_state = copy.deepcopy(state.plugin_state.get(item.id, {}))
    context = RenderContext(
        size=PANEL_SIZE,
        now=now,
        data_dir=plugin_data_dir(data_dir, item.plugin),
        state=plugin_state,
        rng=rng,
        preview=preview,
        requested=requested,
    )
    image = registry.create(item.plugin).render(context, settings)
    if len(json.dumps(plugin_state, allow_nan=False)) > MAX_PLUGIN_STATE_BYTES:
        raise PluginError("il plugin vuole ricordare troppi dati")
    return prepare(image, config.display, info.photographic), plugin_state


class Runner:
    def __init__(
        self,
        registry: PluginRegistry,
        display: Display,
        data_dir: Path,
        rng: random.Random | None = None,
    ) -> None:
        self._registry = registry
        self._display = display
        self._data_dir = data_dir
        self._rng = rng or random.Random()

    def run_once(self, now: datetime, force: bool = False, request: RefreshRequest | None = None) -> RunResult:
        self._remove_expired(now)
        config = load_config(self._data_dir / SETTINGS_FILE)
        state = load_state(self._data_dir / STATE_FILE)
        wanted = request.item if request else None
        decision = decide(config, state, now, force, wanted)
        if not decision.refresh:
            return RunResult(Outcome.SKIPPED, decision.reason)

        failures: list[str] = []
        for item in decision.candidates:
            try:
                shown = request.show if request and item.id == wanted else None
                image, plugin_state = self._render(item, config, state, now, shown)
            except NothingToShow as reason:
                log.info("%s: nulla da mostrare (%s)", item.id, reason)
                continue
            except Exception as error:  # un plugin difettoso non deve fermare la rotazione
                log.exception("il plugin %s (%s) è fallito", item.plugin, item.id)
                detail = str(error) if isinstance(error, QuadrettoError) else type(error).__name__
                failures.append(f"{item.id}: {detail}")
                continue
            return self._present(item, image, plugin_state, config, state, decision, now, failures)

        state.last_error = "; ".join(failures) or None
        save_state(self._data_dir / STATE_FILE, state)
        outcome = Outcome.FAILED if failures else Outcome.SKIPPED
        return RunResult(outcome, state.last_error or "nessun elemento ha qualcosa da mostrare")

    def _remove_expired(self, now: datetime) -> None:
        """Anche in pausa notturna. Se non si riesce a scrivere, lo schermo si aggiorna lo stesso."""
        try:
            for item_id in remove_expired(self._registry, self._data_dir / SETTINGS_FILE, now.date()):
                log.info("%s: scaduto, tolto dalla playlist", item_id)
        except (OSError, AlreadyRunning) as error:
            log.warning("elementi scaduti non tolti (%s)", type(error).__name__)

    def _render(
        self, item: PlaylistItem, config: Config, state: State, now: datetime, requested: str | None = None
    ) -> tuple[Image.Image, dict[str, Any]]:
        return render_item(self._registry, self._data_dir, item, config, state, now, self._rng, requested=requested)

    def _present(
        self,
        item: PlaylistItem,
        image: Image.Image,
        plugin_state: dict[str, Any],
        config: Config,
        state: State,
        decision: Decision,
        now: datetime,
        failures: list[str],
    ) -> RunResult:
        upside_down = config.display.upside_down
        digest = hashlib.sha256(image.tobytes() + bytes([upside_down])).hexdigest()
        unchanged = digest == state.image_digest and not decision.must_refresh
        if not unchanged:
            # Se il pannello fallisce, l'eccezione sale e lo stato non cambia: si riprova al prossimo giro.
            self._display.show(image, upside_down)
            state.image_digest = digest
            state.refreshed_at = now

        state.current_item = item.id
        state.shown_at = now
        state.record(now, item.plugin)
        state.plugin_state[item.id] = plugin_state
        known = {entry.id for entry in config.items}
        state.plugin_state = {key: value for key, value in state.plugin_state.items() if key in known}
        state.last_error = "; ".join(failures) or None
        save_state(self._data_dir / STATE_FILE, state)
        return RunResult(Outcome.UNCHANGED if unchanged else Outcome.UPDATED, item.id)
