"""Aiuti per i plugin che scrivono testo."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .errors import PluginError
from .imaging import WHITE

# Nunito (licenza OFL, accanto al file) è incluso nel progetto: stessa resa sul PC e sul Pi (D17, D20).
FONT_FILE = Path(__file__).resolve().parent.parent / "fonts" / "Nunito-Variable.ttf"
REGULAR_WEIGHT = 400
BOLD_WEIGHT = 700
MIN_FONT_SIZE = 20


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    try:
        font = ImageFont.truetype(str(FONT_FILE), size)
        font.set_variation_by_axes([BOLD_WEIGHT if bold else REGULAR_WEIGHT])
    except OSError as error:
        raise PluginError("font del progetto mancante o illeggibile") from error
    return font


def new_canvas(size: tuple[int, int]) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", size, WHITE)
    draw = ImageDraw.Draw(image)
    # Senza sfumature ai bordi: sul pannello diventerebbero pixel di colori a caso.
    draw.fontmode = "1"
    return image, draw


def draw_fitted(
    draw: ImageDraw.ImageDraw,
    position: tuple[int, int],
    text: str,
    size: int,
    fill: tuple[int, int, int],
    max_width: int,
    bold: bool = False,
    anchor: str = "mm",
) -> int:
    """Scrive il testo riducendo il corpo e infine troncando se non entra in `max_width`; restituisce la larghezza.

    `anchor` è quello di Pillow (es. "mm" centrato, "lm" a sinistra, "rm" a destra, sempre a metà altezza).
    """
    if not text:
        return 0
    font = load_font(size, bold)
    while size > MIN_FONT_SIZE and draw.textlength(text, font=font) > max_width:
        size = max(MIN_FONT_SIZE, size - 4)
        font = load_font(size, bold)
    if draw.textlength(text, font=font) > max_width:
        while text and draw.textlength(text + "…", font=font) > max_width:
            text = text[:-1]
        text += "…"
    draw.text(position, text, font=font, fill=fill, anchor=anchor)
    return int(draw.textlength(text, font=font))


def draw_centered(
    draw: ImageDraw.ImageDraw,
    centre: tuple[int, int],
    text: str,
    size: int,
    fill: tuple[int, int, int],
    max_width: int,
    bold: bool = False,
) -> None:
    """Scrive il testo centrato, riducendo il corpo e infine troncando se non entra in `max_width`."""
    draw_fitted(draw, centre, text, size, fill, max_width, bold, anchor="mm")
