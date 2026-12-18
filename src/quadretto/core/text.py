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


def _split_long_word(draw: ImageDraw.ImageDraw, word: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    """Una parola più larga della riga si spezza per lettere: mai testo fuori dallo schermo."""
    pieces, current = [], ""
    for char in word:
        if current and draw.textlength(current + char, font=font) > width:
            pieces.append(current)
            current = char
        else:
            current += char
    return pieces + [current]


def wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    """Va a capo per parole; gli a capo scritti dall'utente si rispettano, le righe vuote restano."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        current = ""
        for word in paragraph.split():
            for piece in _split_long_word(draw, word, font, width):
                trial = f"{current} {piece}" if current else piece
                if current and draw.textlength(trial, font=font) > width:
                    lines.append(current)
                    current = piece
                else:
                    current = trial
        lines.append(current)
    return lines


def fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    width: int,
    height: int,
    max_size: int,
    min_size: int,
    step: int,
    line_spacing: float,
) -> tuple[int, list[str]]:
    """Il corpo più grande (da `max_size` a `min_size`) con cui il testo sta nel riquadro, con le sue righe.

    Se nemmeno il minimo basta, le righe sono quelle che entrano e l'ultima finisce con «…».
    """
    for size in range(max_size, min_size - 1, -step):
        lines = wrap(draw, text, load_font(size), width)
        if len(lines) * size * line_spacing <= height:
            return size, lines
    font = load_font(min_size)
    rows = max(1, int(height // (min_size * line_spacing)))
    kept = wrap(draw, text, font, width)[:rows]
    last = kept[-1]
    while last and draw.textlength(last + "…", font=font) > width:
        last = last[:-1]
    kept[-1] = last + "…"
    return min_size, kept
