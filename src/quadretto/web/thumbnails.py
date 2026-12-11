"""Miniature delle foto per la griglia: 800x480 sono troppi per decine di foto su un telefono.

Create al primo uso nella cartella del web (il renderer non le vede), dal JPEG già pronto della libreria.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from PIL import Image

from ..core.jsonfile import write_atomic

THUMB_SIZE = (320, 192)
_OPTIONS = {"format": "JPEG", "quality": 82}
_LOCK = threading.Lock()

log = logging.getLogger(__name__)


class Thumbnails:
    def __init__(self, root: Path) -> None:
        self._root = root

    def path_for(self, photo_id: str, frame: Path) -> Path:
        """`photo_id` deve essere già validato dalla libreria (che ha restituito `frame`)."""
        target = self._root / f"{photo_id}.jpg"
        if target.is_file():
            return target
        with _LOCK:
            if not target.is_file():
                self._root.mkdir(parents=True, exist_ok=True)
                with Image.open(frame, formats=("JPEG",)) as image:
                    # draft: il decodificatore JPEG riduce già in lettura, poca memoria e poca CPU.
                    image.draft("RGB", THUMB_SIZE)
                    small = image.convert("RGB").resize(THUMB_SIZE, Image.Resampling.LANCZOS)
                write_atomic(target, lambda handle: small.save(handle, **_OPTIONS))
        return target

    def discard(self, photo_id: str) -> None:
        (self._root / f"{photo_id}.jpg").unlink(missing_ok=True)

    def prune(self, keep: set[str]) -> None:
        """Toglie le miniature di foto che non esistono più (es. eliminate da riga di comando)."""
        if not self._root.is_dir():
            return
        for entry in self._root.iterdir():
            if entry.suffix == ".jpg" and entry.stem not in keep:
                try:
                    entry.unlink()
                except OSError as error:
                    log.warning("miniatura non eliminata (%s)", type(error).__name__)
