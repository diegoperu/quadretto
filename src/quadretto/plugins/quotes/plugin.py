"""Frase del giorno: una frase al giorno da un elenco, in un ordine mescolato che non si ripete finché non sono passate tutte.

Nessuna memoria e nessuna rete: la frase dipende solo dalla data e dal contenuto dell'elenco, quindi l'anteprima della
web e il pannello mostrano sempre la stessa. Non scade mai: l'elenco si può sempre arricchire.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from collections.abc import Mapping, Sequence
from typing import Any

from PIL import Image

from quadretto.core.errors import NothingToShow
from quadretto.core.imaging import BLACK, BLUE, GREEN, ORANGE, RED
from quadretto.core.plugin import Plugin, RenderContext

from . import layout

_COLOURS = {"red": RED, "blue": BLUE, "green": GREEN, "orange": ORANGE, "black": BLACK}


def _shuffled(rows: Sequence[Mapping[str, str]], cycle: int) -> list[int]:
    """Gli indici delle righe in un ordine fisso per questo ciclo; dipende dal contenuto, non dalla posizione."""
    def rank(index: int) -> tuple[bytes, int]:
        row = rows[index]
        return hashlib.sha256(f"{cycle}/{row['text']}\n{row['author']}".encode()).digest(), index

    return sorted(range(len(rows)), key=rank)


def _cycle_order(rows: Sequence[Mapping[str, str]], cycle: int) -> list[int]:
    """L'ordine di un ciclo. Da tre frasi in su la prima del ciclo non è mai l'ultima di quello prima (niente
    ripetizioni due giorni di fila); con una o due frasi l'ordine è sempre lo stesso, quindi alternano."""
    if len(rows) <= 2:
        return _shuffled(rows, 0)
    order = _shuffled(rows, cycle)
    if cycle > 0 and order[0] == _shuffled(rows, cycle - 1)[-1]:
        order[0], order[1] = order[1], order[0]
    return order


def pick(rows: Sequence[Mapping[str, str]], today: dt.date) -> Mapping[str, str]:
    """La frase del giorno: ogni ciclo di `len(rows)` giorni passa tutte le frasi, ciascuna una volta."""
    cycle, position = divmod(today.toordinal(), len(rows))
    return rows[_cycle_order(rows, cycle)[position]]


class QuotesPlugin(Plugin):
    def check(self, settings: Mapping[str, Any], today: dt.date) -> list[str]:
        problems = []
        for row in settings["quotes"]:
            if not row["text"].strip():
                problems.append("Serve il testo della frase.")
        return problems

    def describe_row(self, key: str, row: Mapping[str, Any]) -> tuple[Any, str, str]:
        return (row["text"].lower(), row["author"].lower()), row["text"], row["author"]

    def render(self, context: RenderContext, settings: Mapping[str, Any]) -> Image.Image:
        # Le righe senza testo (scritte a mano nel file: la web non le accetta) non contano.
        rows = [
            {"text": " ".join(row["text"].split()), "author": " ".join(row["author"].split())}
            for row in settings["quotes"]
            if row["text"].strip()
        ]
        if not rows:
            raise NothingToShow("nessuna frase nell'elenco")
        chosen = pick(rows, context.now.date())
        return layout.quote(context.size, chosen["text"], chosen["author"], _COLOURS[settings["colour"]])


def create_plugin() -> Plugin:
    return QuotesPlugin()
