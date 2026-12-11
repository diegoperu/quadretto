"""Lettura con limite di dimensione e scrittura atomica di file (JSON e non)."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, BinaryIO

# Leggibili dal proprietario e dal gruppo del servizio, da nessun altro.
FILE_MODE = 0o640


def read_json(path: Path, max_bytes: int) -> Any:
    with path.open("rb") as handle:
        raw = handle.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("file troppo grande")
    return json.loads(raw.decode("utf-8"))


def write_atomic(path: Path, write: Callable[[BinaryIO], None], mode: int = FILE_MODE) -> None:
    """Scrive su un temporaneo nella stessa cartella e poi sostituisce: mai un file a metà."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            write(handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path: Path, data: Any, mode: int = FILE_MODE) -> None:
    encoded = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    write_atomic(path, lambda handle: handle.write(encoded), mode)
