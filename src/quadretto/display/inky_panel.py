"""Pimoroni Inky Impression 7,3" (pannello AC073TC1A)."""

from __future__ import annotations

from PIL import Image

from ..core.imaging import PANEL_SIZE


class InkyDisplay:
    def show(self, image: Image.Image, upside_down: bool) -> None:
        # Import tardivo: la libreria esiste solo sul Pi, e il timer scatta spesso anche senza nulla da disegnare,
        # quindi numpy e il driver si caricano solo quando il pannello va davvero aggiornato.
        from inky.inky_ac073tc1a import Inky

        if upside_down:
            image = image.transpose(Image.Transpose.ROTATE_180)
        panel = Inky(resolution=PANEL_SIZE)
        # Con un'immagine "P" il driver usa direttamente gli indici come colori.
        panel.set_image(image)
        panel.show()
