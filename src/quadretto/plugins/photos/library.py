"""Archivio delle foto su disco: un solo file per foto, `<id>.jpg`, già 800x480.

Il file caricato non viene conservato (il quadretto non è un backup). I nomi li genera il sistema (data di
caricamento + parte casuale): il nome del file ricevuto non viene mai usato. Non c'è un indice da tenere coerente:
l'interfaccia web può aggiungere e togliere mentre il renderer legge.
"""

from __future__ import annotations

import re
import secrets
import shutil
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from PIL import Image

from quadretto.core.imaging import PANEL_SIZE
from quadretto.core.jsonfile import write_atomic

from .errors import PhotoNotFound, PhotoRejected
from .processing import process

MAX_FILE_BYTES = 25 * 1024 * 1024
MIN_FREE_BYTES = 2 * 1024 * 1024 * 1024
# Alta qualità e colori a piena risoluzione: la retinatura per il pannello avviene dopo, su questi pixel.
_JPEG_OPTIONS = {"format": "JPEG", "quality": 92, "subsampling": 0}

_ID_PATTERN = re.compile(r"[0-9]{20}-[0-9a-f]{8}")
_SUFFIX = ".jpg"
_CHUNK = 1024 * 1024
# Un'immagine alla volta: due elaborazioni insieme (due richieste web) potrebbero esaurire la memoria.
_ONE_AT_A_TIME = threading.Lock()


def _free_bytes(path: Path) -> int:
    return shutil.disk_usage(path).free


def _read_limited(source: BinaryIO) -> bytes:
    chunks, size = [], 0
    while chunk := source.read(_CHUNK):
        size += len(chunk)
        if size > MAX_FILE_BYTES:
            raise PhotoRejected(f"file troppo grande: al massimo {MAX_FILE_BYTES // (1024 * 1024)} MB")
        chunks.append(chunk)
    return b"".join(chunks)


class PhotoLibrary:
    def __init__(self, root: Path, free_bytes: Callable[[Path], int] = _free_bytes) -> None:
        self._root = root
        self._free_bytes = free_bytes

    def add(self, source: BinaryIO) -> str:
        with _ONE_AT_A_TIME:
            self._root.mkdir(parents=True, exist_ok=True)
            if self._free_bytes(self._root) < MIN_FREE_BYTES:
                raise PhotoRejected("spazio quasi esaurito sulla scheda: eliminare qualche foto")
            frame = process(_read_limited(source))
            photo_id = f"{datetime.now(timezone.utc):%Y%m%d%H%M%S%f}-{secrets.token_hex(4)}"
            write_atomic(self._root / f"{photo_id}{_SUFFIX}", lambda handle: frame.save(handle, **_JPEG_OPTIONS))
            return photo_id

    def ids(self) -> list[str]:
        """Foto disponibili, dalla più vecchia alla più recente."""
        if not self._root.is_dir():
            return []
        return sorted(
            entry.stem for entry in self._root.iterdir()
            if entry.suffix == _SUFFIX and _ID_PATTERN.fullmatch(entry.stem)
        )

    def frame_path(self, photo_id: str) -> Path:
        # Unico punto in cui un identificativo esterno diventa un percorso.
        if not _ID_PATTERN.fullmatch(photo_id):
            raise PhotoNotFound("foto inesistente")
        path = self._root / f"{photo_id}{_SUFFIX}"
        if not path.is_file():
            raise PhotoNotFound("foto inesistente")
        return path

    def load_frame(self, photo_id: str) -> Image.Image:
        with Image.open(self.frame_path(photo_id), formats=("JPEG",)) as image:
            if image.size != PANEL_SIZE:
                raise ValueError("immagine pronta di dimensioni inattese")
            image.load()
            return image.convert("RGB")

    def remove(self, photo_id: str) -> None:
        self.frame_path(photo_id).unlink(missing_ok=True)
