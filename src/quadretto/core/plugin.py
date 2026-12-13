"""Contratto dei plugin.

Un plugin è una cartella `quadretto/plugins/<id>/` con:
- `manifest.json`: id, name, version, description, photographic, settings (elenco di campi, vedi `schema.py`);
- `plugin.py`: una funzione `create_plugin()` che restituisce un'istanza di `Plugin`.

Un plugin disegna un'immagine e basta: non tocca il pannello, la playlist o le impostazioni degli altri.
`photographic` = true applica le correzioni per le foto e la retinatura; false mantiene colori netti per testo e
grafica (usare i colori di `imaging.py`).
"""

from __future__ import annotations

import random
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from PIL import Image


@dataclass(frozen=True)
class RenderContext:
    size: tuple[int, int]
    now: datetime
    # Cartella persistente del plugin (es. le foto). Può non esistere ancora.
    data_dir: Path
    # Memoria dell'elemento di playlist, salvata se il disegno riesce. Solo valori compatibili con JSON.
    state: dict[str, Any]
    rng: random.Random


class Plugin(ABC):
    def expired(self, settings: Mapping[str, Any], today: date) -> bool:
        """Vero se l'elemento non avrà mai più nulla da mostrare: viene tolto dalla playlist.

        Ciò che è vuoto solo per ora, o ritorna ogni anno, non è scaduto.
        """
        return False

    def initial_settings(self, today: date) -> Mapping[str, Any]:
        """Valori di un elemento appena aggiunto, dove il predefinito fisso del manifest non basta."""
        return {}

    @abstractmethod
    def render(self, context: RenderContext, settings: Mapping[str, Any]) -> Image.Image:
        """Restituisce un'immagine di dimensione `context.size`.

        `settings` è già validato rispetto al manifest. Solleva `NothingToShow` se non c'è nulla da mostrare.
        """
