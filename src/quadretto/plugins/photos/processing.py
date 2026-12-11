"""Da un file ricevuto (ostile finché non è verificato) all'immagine pronta per lo schermo.

Del file ricevuto restano solo i pixel, ridisegnati in un'immagine nuova: posizione GPS, data, miniature e ogni
altro contenuto allegato non possono sopravvivere.
"""

from __future__ import annotations

import io
import logging

from PIL import Image

from quadretto.core.imaging import PANEL_SIZE, WHITE

from .errors import PhotoRejected
from .layout import compose

# Limiti di dimensione per formato, scelti misurando la memoria usata (lo Zero 2 W ne ha 416 MB in tutto): il
# picco resta intorno ai 200 MB. Un JPEG normale si decodifica già rimpicciolito; gli altri vanno espansi per intero,
# e il decodificatore WebP ne tiene più copie.
MAX_PIXELS = {"JPEG": 64_000_000, "PNG": 16_000_000, "WEBP": 10_000_000}
MAX_PROGRESSIVE_JPEG_PIXELS = 24_000_000
# Pixel effettivamente decodificati. Un JPEG si riduce in decodifica solo quanto permette il lato corto: un panorama
# da 60 megapixel verrebbe espanso quasi per intero (530 MB misurati).
MAX_DECODED_PIXELS = 16_000_000
_DRAFT_SIZE = (max(PANEL_SIZE), max(PANEL_SIZE))

_ACCEPTED = ("JPEG", "PNG", "WEBP")
# "MPO" è un JPEG con immagini aggiuntive in coda (molti telefoni): si usa la prima.
_ALIASES = {"MPO": "JPEG"}
_ORIENTATION_TAG = 0x0112
_TRANSPOSE = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}

log = logging.getLogger(__name__)


def _check(image: Image.Image) -> None:
    """Formato, animazione e dimensioni: si leggono dall'intestazione, prima di decodificare."""
    kind = _ALIASES.get(image.format, image.format)
    if kind not in MAX_PIXELS:
        raise PhotoRejected("formato non ammesso: usare JPEG, PNG o WebP")
    if image.format != "MPO" and getattr(image, "is_animated", False):
        raise PhotoRejected("le immagini animate non sono ammesse")
    progressive = kind == "JPEG" and image.info.get("progressive")
    limit = MAX_PROGRESSIVE_JPEG_PIXELS if progressive else MAX_PIXELS[kind]
    if image.width * image.height > limit:
        raise PhotoRejected(f"immagine troppo grande: al massimo {limit // 1_000_000} megapixel")
    if kind == "JPEG":
        image.draft("RGB", _DRAFT_SIZE)  # da qui `size` è quella che verrà decodificata
    if image.width * image.height > MAX_DECODED_PIXELS:
        raise PhotoRejected("immagine troppo grande o troppo allungata")


def _eight_bit(image: Image.Image) -> Image.Image:
    """Porta l'immagine in RGB, oppure RGBA se ha trasparenza."""
    if image.mode.startswith("I"):  # scala di grigi a 16 bit
        return image.convert("I").point(lambda value: value * (1 / 256)).convert("RGB")
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        return image if image.mode == "RGBA" else image.convert("RGBA")
    return image if image.mode == "RGB" else image.convert("RGB")


def _upright_picture(image: Image.Image) -> Image.Image:
    """Decodifica (i JPEG già ridotti da `_check`), rimpicciolisce, mette su fondo bianco e raddrizza."""
    shorter_side = max(PANEL_SIZE)
    image.load()
    orientation = image.getexif().get(_ORIENTATION_TAG)
    picture = _eight_bit(image)
    # Ridurre subito: le elaborazioni successive lavorano su pochi pixel.
    factor = min(picture.size) // shorter_side
    if factor > 1:
        picture = picture.reduce(factor)
    if picture.mode == "RGBA":
        background = Image.new("RGB", picture.size, WHITE)
        background.paste(picture, mask=picture.getchannel("A"))
        picture = background
    if type(orientation) is int and orientation in _TRANSPOSE:
        return picture.transpose(_TRANSPOSE[orientation])
    return picture.copy()


def process(data: bytes) -> Image.Image:
    try:
        with Image.open(io.BytesIO(data), formats=_ACCEPTED) as image:
            _check(image)
            frame = compose(_upright_picture(image), PANEL_SIZE)
    except PhotoRejected:
        raise
    except Exception as error:  # i decodificatori sollevano eccezioni di ogni tipo su file costruiti male
        log.info("file rifiutato dal decodificatore: %s", type(error).__name__)
        raise PhotoRejected("il file non è un'immagine leggibile") from error
    # Commenti e altri dati del file di partenza non devono passare in quello salvato.
    frame.info.clear()
    return frame
