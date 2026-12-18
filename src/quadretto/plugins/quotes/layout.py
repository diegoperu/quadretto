"""La grafica della frase del giorno: virgolette grandi, testo il più grande possibile, autore in piccolo.

Solo forme e testo, colori puri del pannello. A parità di dati l'immagine è identica, così il pannello non viene
ridisegnato senza motivo.
"""

from __future__ import annotations

from PIL import Image

from quadretto.core.imaging import BLACK
from quadretto.core.text import draw_fitted, fit_text, load_font, new_canvas

Colour = tuple[int, int, int]

MARGIN_X = 70
# Il segno delle virgolette sta nella parte alta del suo riquadro: si misura dove si vede, non dall'ancora.
MARK_GLYPH_OFFSET = 36
MARK_MIN_CENTRE_Y = 64
MARK_GAP = 52
MARK_SIZE = 190
TEXT_TOP = 118
AUTHOR_CENTRE_Y = 436
RULE_Y = 392
RULE_HALF_WIDTH = 36
# Senza autore il testo può scendere fin quasi in fondo.
BOTTOM_WITH_AUTHOR = 376
BOTTOM_WITHOUT_AUTHOR = 448
MAX_SIZE = 64
MIN_SIZE = 26
STEP = 2
LINE_SPACING = 1.2
OPENING_MARK = "“"


def quote(size: tuple[int, int], text: str, author: str, accent: Colour) -> Image.Image:
    image, draw = new_canvas(size)
    width = size[0]
    usable = width - 2 * MARGIN_X
    centre = width // 2

    bottom = BOTTOM_WITH_AUTHOR if author else BOTTOM_WITHOUT_AUTHOR
    box_height = bottom - TEXT_TOP
    font_size, lines = fit_text(draw, text, usable, box_height, MAX_SIZE, MIN_SIZE, STEP, LINE_SPACING)
    font = load_font(font_size)
    block = len(lines) * font_size * LINE_SPACING
    y = TEXT_TOP + (box_height - block) / 2
    # Le virgolette stanno attaccate al testo, non al bordo dello schermo.
    mark_y = max(MARK_MIN_CENTRE_Y, y - MARK_GAP) + MARK_GLYPH_OFFSET
    draw.text((centre, mark_y), OPENING_MARK, font=load_font(MARK_SIZE, bold=True), fill=accent, anchor="mm")
    for line in lines:
        draw.text((centre, y + font_size * LINE_SPACING / 2), line, font=font, fill=BLACK, anchor="mm")
        y += font_size * LINE_SPACING

    if author:
        draw.line((centre - RULE_HALF_WIDTH, RULE_Y, centre + RULE_HALF_WIDTH, RULE_Y), fill=accent, width=4)
        draw_fitted(draw, (centre, AUTHOR_CENTRE_Y), author, 32, BLACK, usable, bold=True)
    return image
