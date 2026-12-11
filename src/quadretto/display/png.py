"""Salva ciò che si vedrebbe sul pannello: per le prove sul PC e per l'anteprima nell'interfaccia."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from ..core.jsonfile import write_atomic


class PngDisplay:
    def __init__(self, path: Path) -> None:
        self._path = path

    def show(self, image: Image.Image, upside_down: bool) -> None:
        # Il capovolgimento dipende da come è montata la cornice: l'anteprima resta diritta.
        write_atomic(self._path, lambda handle: image.save(handle, format="PNG"))
