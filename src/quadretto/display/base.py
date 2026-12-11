"""Interfaccia di un'uscita grafica."""

from __future__ import annotations

from typing import Protocol

from PIL import Image


class Display(Protocol):
    def show(self, image: Image.Image, upside_down: bool) -> None:
        """Mostra un'immagine preparata (modalità "P", indici = colori del pannello)."""


class CompositeDisplay:
    """Invia la stessa immagine a più uscite, nell'ordine dato."""

    def __init__(self, *displays: Display) -> None:
        self._displays = displays

    def show(self, image: Image.Image, upside_down: bool) -> None:
        for display in self._displays:
            display.show(image, upside_down)
