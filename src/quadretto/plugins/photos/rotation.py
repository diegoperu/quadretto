"""Quale foto tocca. La memoria ha dimensione fissa, qualunque sia il numero di foto.

In ordine casuale ogni giro è un mescolamento definito da un seme: le foto si ordinano per impronta di
"seme + identificativo", quindi si vedono tutte prima di ripeterne una, senza dover ricordare quali.
"""

from __future__ import annotations

import hashlib
import random
from bisect import bisect_right
from collections.abc import Iterator, Mapping, Sequence
from typing import Any


def _text(memory: Mapping[str, Any], key: str) -> str:
    value = memory.get(key)
    return value if isinstance(value, str) else ""


def _sequential(ids: Sequence[str], memory: Mapping[str, Any]) -> Iterator[tuple[str, dict[str, str]]]:
    ordered = sorted(ids)
    start = bisect_right(ordered, _text(memory, "last"))
    for photo_id in ordered[start:] + ordered[:start]:
        yield photo_id, {"last": photo_id}


def _shuffled(
    ids: Sequence[str], memory: Mapping[str, Any], rng: random.Random
) -> Iterator[tuple[str, dict[str, str]]]:
    seed, after, last = _text(memory, "seed"), _text(memory, "after"), _text(memory, "last")

    def key(photo_id: str) -> str:
        return hashlib.sha256(f"{seed}:{photo_id}".encode()).hexdigest()

    ordered = sorted(ids, key=key)
    pending = [photo_id for photo_id in ordered if key(photo_id) > after] if seed else []
    if not pending:  # giro finito (o primo): si rimescola
        seed = f"{rng.getrandbits(64):016x}"
        ordered = sorted(ids, key=key)
        # Se il nuovo giro comincerebbe dalla foto appena vista, la si salta.
        pending = ordered[1:] if len(ordered) > 1 and ordered[0] == last else ordered
    # Dopo quelle in programma, le altre: servono solo se le prime risultassero illeggibili.
    for photo_id in pending + [other for other in sorted(ids, key=key) if other not in pending]:
        yield photo_id, {"seed": seed, "after": key(photo_id), "last": photo_id}


def upcoming(
    ids: Sequence[str], order: str, memory: Mapping[str, Any], rng: random.Random
) -> Iterator[tuple[str, dict[str, str]]]:
    """Foto da provare, in ordine di preferenza, ciascuna con la memoria da salvare se è quella mostrata."""
    if order == "random":
        return _shuffled(ids, memory, rng)
    return _sequential(ids, memory)
