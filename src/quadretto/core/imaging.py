"""Colori del pannello ACeP a 7 colori e preparazione dell'immagine.

Il risultato è un'immagine in modalità "P" i cui indici (0-6) sono i codici colore del pannello: il driver `inky`
li usa così come sono, quindi l'anteprima PNG mostra gli stessi pixel che andranno sullo schermo.
"""

from __future__ import annotations

from PIL import Image, ImageEnhance

from .config import DisplaySettings

PANEL_SIZE = (800, 480)

# Colori che i plugin usano per testo e grafica. L'ordine è il codice colore del pannello.
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
GREEN = (0, 255, 0)
BLUE = (0, 0, 255)
RED = (255, 0, 0)
YELLOW = (255, 255, 0)
ORANGE = (255, 140, 0)
PURE_PALETTE = (BLACK, WHITE, GREEN, BLUE, RED, YELLOW, ORANGE)

# Resa approssimata dei sette colori sul pannello reale (valori della libreria Pimoroni `inky`).
_MEASURED_PALETTE = (
    (0, 0, 0),
    (217, 242, 255),
    (3, 124, 76),
    (27, 46, 198),
    (245, 80, 34),
    (255, 255, 68),
    (239, 121, 44),
)


def panel_palette(saturation: float) -> tuple[tuple[int, int, int], ...]:
    """Miscela colori puri (0) e resa reale del pannello (1), come fa la libreria `inky`."""
    return tuple(
        tuple(int(m * saturation + p * (1.0 - saturation)) for m, p in zip(measured, pure))
        for measured, pure in zip(_MEASURED_PALETTE, PURE_PALETTE)
    )


def _flatten(palette: tuple[tuple[int, int, int], ...]) -> list[int]:
    return [channel for colour in palette for channel in colour]


def _palette_image(palette: tuple[tuple[int, int, int], ...]) -> Image.Image:
    holder = Image.new("P", (1, 1))
    holder.putpalette(_flatten(palette))
    return holder


def prepare(image: Image.Image, display: DisplaySettings, photographic: bool) -> Image.Image:
    if image.size != PANEL_SIZE:
        raise ValueError(f"il plugin deve restituire un'immagine {PANEL_SIZE[0]}x{PANEL_SIZE[1]}")
    picture = image.convert("RGB")
    preview = panel_palette(display.saturation)
    if photographic:
        for enhancer, factor in (
            (ImageEnhance.Brightness, display.brightness),
            (ImageEnhance.Contrast, display.contrast),
            (ImageEnhance.Color, display.color),
            (ImageEnhance.Sharpness, display.sharpness),
        ):
            picture = enhancer(picture).enhance(factor)
        result = picture.quantize(palette=_palette_image(preview), dither=Image.Dither.FLOYDSTEINBERG)
    else:
        # Testo e grafica: niente retinatura, ogni colore puro finisce sul colore omonimo del pannello.
        result = picture.quantize(palette=_palette_image(PURE_PALETTE), dither=Image.Dither.NONE)
    result.putpalette(_flatten(preview))
    return result
